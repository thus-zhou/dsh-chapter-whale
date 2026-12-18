"""Per-binding reasoning settings, independent of credentials and model routing."""
LEVELS=('auto','off','minimal','low','medium','high','xhigh','max')


def validate(value):
    if not isinstance(value,str) or value not in LEVELS:
        raise ValueError('思考强度必须为auto、off、minimal、low、medium、high、xhigh或max')
    return value


def selected(config,role,binding=None):
    """Explicit role setting wins; inherited connections keep role preferences."""
    own=config.get('roles',{}).get(role,{}) if config.get('multi_model') else {}
    default=config.get('default_binding',{})
    source=binding if binding is not None else own if own.get('provider_id') else default
    return validate(own.get('reasoning_effort',source.get('reasoning_effort','auto')))


AUTO_THINKING_MODELS={'deepseek-flash','glm-5.3','glm-5.3-flash','glm-5.3-flashx'}


def auto_level(role,model):
    """Safe "auto" thinking level for a role on a model, or None (provider default).

    Planning (A) thinks hard everywhere. Review (D) thinks hard on full models
    but only lightly on flash models: in the 0.8.6 real run deepseek-flash at
    high spent the whole review budget on thinking and returned nothing.
    Writing, polishing and arbitration stay light.
    """
    name=str(model or '').casefold().split('/')[-1]
    if not (name.startswith('deepseek-v4') or name in AUTO_THINKING_MODELS):
        return None
    flash='flash' in name
    if role=='A':return 'high'
    if role=='D':return 'low' if flash else 'high'
    return 'low'


def apply(client,role,setting):
    setting=validate(setting)
    client.reasoning_setting=setting
    if setting=='auto':
        client.reasoning_effort=auto_level(role,client.model)
    else:client.reasoning_effort=None if setting=='off' else setting
    return client


# ---------------------------------------------------------------------------
# Per-model thinking profiles.
#
# Every provider exposes thinking differently (DeepSeek: thinking switch plus
# low/high/max, Qwen: a token budget, Doubao: minimal..high, OpenAI: none..
# xhigh ...).  A profile lists the levels a model really honours and turns a
# level into the provider's own request fields, so "medium" never silently
# becomes a different level and an unsupported "off" is never offered.
# ---------------------------------------------------------------------------
from urllib.parse import urlsplit as _urlsplit

ORDER=('off','minimal','low','medium','high','xhigh','max')
LABELS={'auto':'自动','off':'不思考','minimal':'极速','low':'轻度','medium':'适中','high':'深度','xhigh':'超深','max':'极致'}
HINTS={'auto':'交给模型和任务阶段决定','off':'直接回答，最快最省',
       'minimal':'几乎不思考，最快','low':'稍作思考，速度优先','medium':'速度与质量平衡',
       'high':'认真推敲，适合大纲与审稿','xhigh':'反复推敲，更慢更贵','max':'最长思考，最慢也最贵'}
_QWEN_BUDGET={'minimal':512,'low':2048,'medium':8192,'high':24576,'xhigh':32768}


def _host(base_url):
    try:return (_urlsplit(base_url or '').hostname or '').lower()
    except ValueError:return ''


def _effort_field(mapping):
    return lambda level:{'reasoning_effort':mapping.get(level,level)}


def _deepseek(level):
    if level=='off':return {'thinking':{'type':'disabled'}}
    return {'thinking':{'type':'enabled'},'reasoning_effort':level}


def _qwen(level):
    if level=='off':return {'enable_thinking':False}
    budget=_QWEN_BUDGET.get(level)
    return {'enable_thinking':True,**({'thinking_budget':budget} if budget else {})}


def _openrouter(level):
    if level=='off':return {'reasoning':{'enabled':False}}
    return {'reasoning':{'effort':{'max':'xhigh'}.get(level,level)}}


def _generic(level):
    return {'reasoning_effort':'none' if level=='off' else level}


def profile(model,base_url=''):
    """Return (family, levels, native) for a model; levels exclude "auto"."""
    name=str(model or '').casefold().split('/')[-1]
    host=_host(base_url)
    local=host in {'127.0.0.1','localhost','::1'}
    if local:
        # DSH's own channel translates OpenAI effort names for its upstream.
        family,levels,_=profile(model,'')
        return (family,levels,_generic) if levels else ('local',(),_generic)
    if 'openrouter.ai' in host:
        family,levels,_=profile(model,'')
        return ('openrouter',levels,_openrouter) if levels else ('openrouter',(),_openrouter)
    if name.startswith('deepseek-') or name=='deepseek-flash':
        return 'deepseek',('off','low','high','max'),_deepseek
    if name.startswith('glm-'):
        if any(name.startswith(p) for p in ('glm-4.5','glm-4.6','glm-4.7','glm-5')):
            return 'glm',('off','low','high','max'),_deepseek
        return 'glm',(),_generic
    if name.startswith('kimi-k3') or name.startswith('kimi-k4'):
        return 'kimi',('low','high','max'),_effort_field({})
    if name.startswith('minimax-m'):
        return 'minimax',('low','medium','high','xhigh','max'),_effort_field({})
    if name.startswith('doubao-seed') or name.startswith('dola-seed'):
        return 'doubao',('minimal','low','medium','high'),_effort_field({})
    if name.startswith('qwq') or (name.startswith('qwen') and 'thinking' in name):
        return 'qwen',('minimal','low','medium','high','xhigh','max'),_qwen
    if name.startswith('qwen3') or name.startswith('qwen-plus') or name.startswith('qwen-max') \
            or name.startswith('qwen-flash') or name.startswith('qwen-turbo'):
        return 'qwen',('off','minimal','low','medium','high','xhigh','max'),_qwen
    if name.startswith('gemini-2.5'):
        levels=('low','medium','high') if 'pro' in name else ('off','low','medium','high')
        return 'gemini',levels,_effort_field({'off':'none'})
    if name.startswith('gemini-') and not name.startswith(('gemini-1','gemini-2.0')):
        return 'gemini',('low','medium','high'),_effort_field({})
    major=name[4:].split('.')[0].split('-')[0] if name.startswith('gpt-') else ''
    if major.isdigit() and int(major)>=5:
        dotted=not name.startswith('gpt-5') or name.startswith('gpt-5.')
        levels=('off','minimal','low','medium','high','xhigh') if dotted else ('minimal','low','medium','high')
        return 'openai',levels,_effort_field({'off':'none'})
    if name[:2] in {'o1','o3','o4'} and (len(name)==2 or not name[2].isdigit()):
        return 'openai',('low','medium','high'),_effort_field({})
    return 'plain',(),_generic


def levels_for(model,base_url=''):
    """Levels a model honours, in slider order, always starting with auto."""
    return ['auto',*[level for level in ORDER if level in profile(model,base_url)[1]]]


PREFERENCE={'off':('off','minimal','low'),'minimal':('minimal','off','low'),'low':('low','minimal','medium'),
            'medium':('medium','high','low'),'high':('high','xhigh','medium'),
            'xhigh':('xhigh','high','max'),'max':('max','xhigh','high')}


def nearest(setting,levels):
    """Nearest supported level: the agreed preference order, then by distance."""
    if setting=='auto' or not levels:return 'auto'
    for candidate in PREFERENCE.get(setting,(setting,)):
        if candidate in levels:return candidate
    rank=ORDER.index(setting)
    return min(levels,key=lambda level:(abs(ORDER.index(level)-rank),-ORDER.index(level)))


def closest(setting,model,base_url=''):
    """Map a saved level onto one this model supports (e.g. medium on DeepSeek -> high)."""
    return nearest(validate(setting),profile(model,base_url)[1])


def native_options(model,base_url,setting):
    """Request fields for an explicit level, or {} for auto / non-thinking models."""
    setting=validate(setting)
    if setting=='auto':return {}
    _,levels,native=profile(model,base_url)
    if not levels:return {}
    return native(closest(setting,model,base_url))
