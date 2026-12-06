"""Read-only OFM channel metadata and explicit, loopback-only gateway import.

Never read the host credential vault, log in, claim credits or change dsh settings.
The channel gateway is NOT OFM's anonymous forward listener.
"""
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from integration import bridge, writer_runner, providers

CHANNELS = (
    ('codearts','CodeArts','华为云','CA'),
    ('buddy','WorkBuddy 国内版','腾讯','WB'),
    ('workbuddy','WorkBuddy 国际版','腾讯','WI'),
    ('lobsterai','LobsterAI','有道','LA'),
    ('qoder','Qoder','阿里系','QD'),
    ('qodercn','Qoder 中国版','阿里系','QC'),
    ('trae','TRAE','字节','TR'),
    ('cline','Cline','Cline','CL'),
    ('loomy','Loomy','讯飞','LM'),
    ('raccoon','Raccoon','商汤','RC'),
    ('minimax','MiniMax Code','MiniMax','MM'),
    ('zcode','ZCode','智谱','ZC'),
    ('gemini','Gemini','Google Code Assist','GM'),
)
CHANNEL_IDS={x[0] for x in CHANNELS}


def home():return Path(os.environ.get('DSH_HOME') or (Path.home()/'.dsh')).expanduser()


def token_saver_enabled(settings):
    """Prompt compression gate: only an explicit ``enabled === false`` passes.

    A missing section, a partial section or an unknown value must be treated as
    "still on" — the old ``is True`` check let an absent field send raw prose.
    """
    if not isinstance(settings, dict):
        return True
    section = settings.get('tokenSaver')
    if not isinstance(section, dict):
        return True
    return section.get('enabled') is not False


def ofm_token_saver_enabled(path):
    """Prompt compression state of the app-managed OFM standalone service.

    Its launcher always starts with ``preservePrompts`` (token saving off), so a
    missing settings file is not evidence of shaping; an existing file is read
    fail-closed like the dsh plugin settings.
    """
    target = Path(path)
    if not target.is_file():
        return False
    return token_saver_enabled(writer_runner.strict_json(target, {}))


def cache_path():return bridge.RUNTIME_ROOT/'free-channel-catalog.json'


def verify_endpoint(base_url):
    from urllib.parse import urlsplit
    parts=urlsplit(base_url)
    if parts.scheme!='http' or parts.hostname!='127.0.0.1' or parts.path!='/v1' or parts.query or parts.fragment or parts.username or parts.password:
        raise ValueError('账号渠道网关仅允许本机127.0.0.1的/v1端点')
    if parts.port not in owned_ports("127.0.0.1"):raise ValueError('账号渠道网关不可用或端口已换用，尚未发送密钥')


def read_object(path):
    if not path.exists():return {}
    if path.is_symlink() or path.stat().st_size>2*1024*1024:raise ValueError('渠道元数据不安全或过大')
    value=writer_runner.strict_json(path,{})
    if not isinstance(value,dict):raise ValueError('渠道元数据损坏，请在 dsh 检查；本助手不会覆盖它')
    return value


HOST_PROCESS_RE = re.compile(r'^(node|nodejs|electron|dsh|deepseek)', re.IGNORECASE)
# A process *name* is not an install path: any same-user ``node`` may listen on
# a port and would then receive the gateway key. Require the kernel-reported
# executable/command line to carry a DSH-family install path as well.
OWNER_PATH_MARKERS = ('our-free-model', 'ofm_service.mjs', 'dsh-chapter-whale',
    'chapter-whale', 'deepseek harness', 'deepseek-harness')
_EXE_DSH_RE = re.compile(r'(?:^|[/\\])\.?dsh(?:[/\\]|$)')
_ARG_DSH_RE = re.compile(r'(?:^|[/\\])\.?dsh[/\\]|[/\\]\.?dsh$')


def _proc_identity(pid):
    """Kernel-reported ``exe``/``cmdline`` for a listener, or ``None``.

    Linux uses ``/proc``; other Unix hosts fall back to ``ps`` because they do
    not expose ``/proc``. Any read failure returns ``None`` so the caller can
    reject instead of trusting a bare command name.
    """
    text = str(pid or '').strip()
    if not text.isdigit():
        return None
    if sys.platform.startswith('linux'):
        base = Path('/proc') / text
        try:
            exe = os.readlink(base / 'exe')
            cmdline = (base / 'cmdline').read_bytes().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
        except (OSError, ValueError):
            return None
    else:
        try:
            probe = subprocess.run(['ps', '-p', text, '-o', 'command='], capture_output=True, text=True, timeout=4)
        except (OSError, subprocess.SubprocessError):
            return None
        if probe.returncode:
            return None
        cmdline = (probe.stdout or '').strip()
        exe = cmdline.split(' ', 1)[0] if cmdline else ''
    if not exe or not cmdline:
        return None
    return {'exe': exe, 'cmdline': cmdline}


def _path_has_owner_marker(token):
    normalized = str(token or '').replace('\\', '/').casefold()
    if any(marker in normalized for marker in OWNER_PATH_MARKERS):
        return True
    return bool(_ARG_DSH_RE.search(normalized))


def _identity_owned(identity):
    if not isinstance(identity, dict):
        return False
    exe = str(identity.get('exe') or '').replace('\\', '/').casefold()
    if any(marker in exe for marker in OWNER_PATH_MARKERS) or _EXE_DSH_RE.search(exe):
        return True
    cmdline = str(identity.get('cmdline') or '').casefold()
    try:
        tokens = shlex.split(cmdline, posix=True)
    except ValueError:
        tokens = cmdline.split()
    non_flags = [tok for tok in tokens if tok and not tok.startswith('-')]
    # P2-B15: inspect only executable / entry script path tokens (not arbitrary
    # trailing positional arguments like `node /tmp/evil.js deepseek`).
    for idx, tok in enumerate(non_flags[:2]):
        if idx == 1 and '/' not in tok and '\\' not in tok and not tok.endswith(('.js', '.mjs', '.cjs')):
            continue
        if _path_has_owner_marker(tok):
            return True
    return False


def _loopback_port(name, address=None):
    prefixes = {"127.0.0.1": ("127.0.0.1:",), "::1": ("[::1]:",)}
    for prefix in prefixes[address] if address else ('127.0.0.1:', '[::1]:'):
        if name.startswith(prefix):
            try:
                port = int(name[len(prefix):])
            except ValueError:
                return None
            return port if 1 <= port <= 65535 else None
    return None


def _parse_lsof_listeners(text, address=None):
    """Group ``lsof -F pcn`` output into ``{pid, command, ports}`` records."""
    rows = []
    current = None
    for line in str(text or '').splitlines():
        if not line:
            continue
        if line[0] == 'p':
            current = {'pid': line[1:].strip(), 'command': '', 'ports': set()}
            rows.append(current)
        elif current is None:
            continue
        elif line[0] == 'c':
            current['command'] = line[1:].strip()
        elif line[0] == 'n':
            port = _loopback_port(line[1:].strip(), address)
            if port:
                current['ports'].add(port)
    return rows


def _host_process(command, pid=None):
    """Accept only DSH host families proven by their kernel-reported path.

    ``pid`` is required: a command name alone (``node``) is not ownership. A
    listener whose ``/proc`` identity cannot be read is rejected, not trusted.
    """
    cmd_name = Path(str(command or '')).name
    identity = _proc_identity(pid)
    if not isinstance(identity, dict):
        return False
    if not HOST_PROCESS_RE.match(cmd_name):
        exe_name = Path(str(identity.get('exe') or '')).name
        # Node.js 24+ on Linux sets /proc/<pid>/comm to "MainThread" (lsof `c`
        # field); verify the kernel executable basename is still a host binary.
        if cmd_name.casefold() not in ('mainthread', 'mainthrea') or not HOST_PROCESS_RE.match(exe_name):
            return False
    return _identity_owned(identity)


def owned_ports(address=None):
    """Do not send a key to a port until its owner is the installed DSH host."""
    if address not in (None, "127.0.0.1", "::1"):
        raise ValueError("网关归属仅支持明确的本机回环地址")
    if os.name!='nt':
        # `-u <uid>` restricts lsof to the current user; `-F pcn` emits
        # pid/command/name records so the listener owner can be checked
        # instead of trusting every loopback port on the machine.
        args=['lsof','-nP']
        uid=getattr(os,'getuid',None)
        if callable(uid):
            try:args+=['-a','-u',str(uid())]
            except OSError:pass
        args+=['-iTCP','-sTCP:LISTEN','-F','pcn']
        try:
            out=subprocess.run(args,capture_output=True,text=True,timeout=8)
        except (OSError,subprocess.SubprocessError):
            return []
        if out.returncode not in (0,1):
            return []
        ports=set()
        for row in _parse_lsof_listeners(out.stdout, address):
            if _host_process(row['command'], row.get('pid')):
                ports.update(row['ports'])
        return sorted(ports)
    local = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local')))
    pf = Path(os.environ.get('ProgramFiles', r'C:\Program Files'))
    candidates = [
        str(local / 'Programs/DeepSeek Harness/DeepSeek Harness.exe'),
        str(pf / 'DeepSeek Harness/DeepSeek Harness.exe'),
        str(local / 'Programs/DeepSeek Harness/resources/runtime/node/node.exe'),
        str(local / 'Programs/DeepSeek Harness/resources/node/node.exe'),
        str(pf / 'DeepSeek Harness/resources/runtime/node/node.exe'),
    ]
    script=windows_owned_ports_script(candidates, address)
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',script],capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:raise ValueError('暂时无法核实 dsh 监听进程，尚未发送密钥')
    ports=json.loads(result.stdout.decode('utf-8-sig').strip() or '[]')
    return sorted(p for p in ports if type(p) is int and 1<=p<=65535)


def windows_owned_ports_script(candidates, address=None):
    """Exact install-path ownership only; no substring matches.

    A ``-like '*DeepSeek Harness*'`` clause let any standard user place a
    listener at ``C:\\Users\\Public\\DeepSeek Harness\\evil.exe`` and receive the
    gateway key.
    """
    escaped = ','.join("'" + p.replace("'", "''") + "'" for p in candidates)
    addresses = {None: "'127.0.0.1','::1'", "127.0.0.1": "'127.0.0.1'", "::1": "'::1'"}[address]
    return f"""$ErrorActionPreference='Stop'
$taskHosts=@({escaped})
$taskOwners=@(Get-CimInstance Win32_Process | Where-Object {{$_.ExecutablePath -in $taskHosts}} | Select-Object -ExpandProperty ProcessId)
if ($taskOwners.Count -eq 0) {{ Write-Output '[]'; exit }}
$taskPorts=@(Get-NetTCPConnection -State Listen | Where-Object {{$_.LocalAddress -in @({addresses}) -and $_.OwningProcess -in $taskOwners}} | Select-Object -ExpandProperty LocalPort -Unique)
ConvertTo-Json -InputObject $taskPorts -Compress
"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def get_json(url,key=None):
    headers={'Accept':'application/json'}
    if key:headers['Authorization']='Bearer '+key
    request=Request(url,headers=headers)
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=8) as response:
        body=response.read(2*1024*1024+1)
    if len(body)>2*1024*1024:raise ValueError('网关模型清单过大')
    return json.loads(body)


def scan(port=None):
    if port is not None and (type(port) is not int or not 1<=port<=65535):raise ValueError('端口应为1–65535')
    state=read_object(home()/'channel-pack/state.json')
    if state.get('gatewayEnabled') is False:raise ValueError('账号渠道网关已关闭，请在 dsh 中启用；不会自动改动开关')
    ports=owned_ports("127.0.0.1")
    if port is not None and port not in ports:raise ValueError('该端口并非已核实的 dsh 本机监听端口')
    candidates=[port] if port is not None else ports
    # Only this purpose-specific gateway key, not the dsh credential vault.
    key_path=home()/'openai-gateway/api-key'
    if not key_path.is_file() or key_path.is_symlink() or key_path.stat().st_size>8192:raise ValueError('未找到本机账号渠道网关密钥，请在插件中核对')
    key=key_path.read_text(encoding='utf-8').strip()
    if not key or any(ord(c)<33 for c in key):raise ValueError('本机网关密钥格式异常')
    for candidate in candidates:
        endpoint=f'http://127.0.0.1:{candidate}/v1'
        try:
            # Require this gateway's unauthenticated rejection before using key.
            try:get_json(endpoint+'/models')
            except HTTPError as exc:
                if exc.code!=401:continue
                body=exc.read(4096)
                if json.loads(body).get('error',{}).get('code')!='invalid_api_key':continue
            else:continue
            raw=get_json(endpoint+'/models',key)
            models=[]
            for row in raw.get('data',[]):
                identity=row.get('id') if isinstance(row,dict) else None
                if isinstance(identity,str) and 0<len(identity)<=200 and not any(ord(c)<32 for c in identity):
                    channel,separator,model=identity.partition('/')
                    if channel in CHANNEL_IDS and separator and model:models.append({'id':identity,'channel':channel})
            if not models:continue
            return {'endpoint':endpoint,'models':list({x['id']:x for x in models}.values()),'checked_at':bridge.now_iso()},key
        except (OSError,ValueError,AttributeError,TypeError):continue
    raise ValueError('尚未读到账号渠道模型。请保持 dsh 运行，并在插件“白嫖模型接入→网关”核对端口；未调用生成模型')


def snapshot(config,db_path):
    state=read_object(home()/'channel-pack/state.json')
    settings=read_object(home()/'our-free-model/settings.json')
    cache=read_object(cache_path())
    accounts=state.get('accounts',[])
    if not isinstance(accounts,list) or any(not isinstance(a,dict) for a in accounts):raise ValueError('渠道账号索引损坏')
    from integration import costs
    from zoneinfo import ZoneInfo
    day=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
    events=costs.event_rows(db_path) if Path(db_path).is_file() else []
    today=[]
    for event in events:
        try:
            at=datetime.fromisoformat(event.get('created_at','')).astimezone(ZoneInfo('Asia/Shanghai'))
            if at.date().isoformat()==day:today.append(event)
        except (ValueError,TypeError):continue
    rows=[]
    for identity,name,org,mark in CHANNELS:
        selected=[p for p in config.get('providers',{}).values() if p.get('protocol')=='dsh_channel' and p.get('channel_id')==identity]
        identifiers={p['id'] for p in selected}
        usage=[e for e in today if e.get('provider_id') in identifiers]
        tokens=sum(int(e.get('input_tokens') or 0)+int(e.get('output_tokens') or 0) for e in usage)
        local=[a for a in accounts if a.get('provider')==identity]
        models=[x['id'] for x in cache.get('models',[]) if x.get('channel')==identity]
        rows.append({'id':identity,'name':name,'org':org,'mark':mark,'accounts':len(local),
            'enabled_accounts':sum(a.get('enabled') is not False for a in local),'models':models,
            'imported':bool(selected),'provider_ids':list(identifiers),'today_calls':len(usage),'today_tokens':tokens,
            'usage_unknown':sum(e.get('metering')!='reported' for e in usage),
            'official_balance':None,'balance_source':'not_exposed_by_inference_gateway'})
    return {'channels':rows,'connected_channels':sum(x['accounts']>0 for x in rows),'channel_count':len(rows),
        'gateway_enabled':state.get('gatewayEnabled') is not False,'endpoint':cache.get('endpoint'),
        'checked_at':cache.get('checked_at'),'compression_enabled':token_saver_enabled(settings),
        'model_count':sum(len(x['models']) for x in rows),'today':day,
        'management':'请在 dsh → Our Free Model → 白嫖模型接入中添加账号、刷新官方余额或领取额度。',
        'notice':'本地调用量不是官方剩余额度；网关可能包含付费模型，不自动标记为免费。'}


def import_channel(config,payload,known_projects=None):
    channel=payload.get('channel_id')
    if channel not in CHANNEL_IDS:raise ValueError('渠道无效')
    if payload.get('authorize_project') is not True:raise ValueError('请确认本项目正文及必要记忆的渠道处理授权')
    projects=set()
    if isinstance(payload.get('projects'), list):
        projects={str(Path(p).resolve()) for p in payload['projects'] if isinstance(p,str) and p}
    elif isinstance(payload.get('project'), str) and payload['project']:
        projects={str(Path(payload['project']).resolve())}
    # Never fall back to “every enabled job”: an import without an explicit
    # project must be rejected, not silently granted the whole library.
    if not projects:raise ValueError('请先选择或创建需要授权的作品，再导入渠道')
    if known_projects is not None:
        known={str(Path(p).resolve()) for p in known_projects if p}
        projects&=known
        if not projects:raise ValueError('请选择已登记的作品，不扩大隐私授权范围')
    catalog,key=scan(payload.get('port'))
    models=[x['id'] for x in catalog['models'] if x['channel']==channel]
    if not models:raise ValueError('此渠道未返回可用模型，请先在 dsh 登录并刷新模型')
    existing=next((k for k,p in config.get('providers',{}).items() if p.get('protocol')=='dsh_channel' and p.get('channel_id')==channel),None)
    name=next(x[1] for x in CHANNELS if x[0]==channel)
    updated,identity=providers.save(config,existing,{'name':'OFM · '+name,'base_url':catalog['endpoint'],
        'api_key':key,'protocol':'dsh_channel','allowed_projects':list(projects)})
    updated['providers'][identity].update(channel_id=channel,models=models,last_check={'at':catalog['checked_at'],'status':'models_read','count':len(models)})
    return updated,identity,catalog
