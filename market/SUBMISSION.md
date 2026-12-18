# 0.8.6 插件市场同步记录

更新日期：2026-12-18。版本 `0.8.6`；Windows 轻量包复用固定 `v0.7.0` 运行时，安装本包后端；macOS 使用隔离 Python 环境。

| 渠道 | 本轮状态 | 证据 |
| --- | --- | --- |
| GitHub Release | 已公开，包 11,008,784 字节 | [v0.8.6](https://github.com/thus-zhou/dsh-chapter-whale/releases/tag/v0.8.6) |
| npm | 已公开，latest=0.8.6，公开下载与 GitHub 包逐字节一致；npmmirror 已同步 | [发布](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/50213805922) |
| 自托管市场 | index.json、catalog-entry.yml、losebird-entry.json 已更新为 0.8.6 | [索引](index.json) |
| awesome-dsh-plugin / dshmarket | 0.8.5 更新 PR #22057 已合并；0.8.6 更新 PR 见 [机器记录](submissions.json) | [PR #22057](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin/pull/22057) |
| losebird | 已收录，等待按 npm 自动刷新 | [公开目录](https://raw.githubusercontent.com/losebird/dsh-plugin-market/main/registry/all.json) |
| Open Plugin Market、DSH Plugin Hub | 既有收录，按 npm 索引刷新；不重复投稿 | [机器记录](submissions.json) |
| 2BingLing、bradeGithub、LivXue | 保留自动发现资料，第三方缓存刷新单独核对 | [机器记录](submissions.json) |

[源代码跨平台检查](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/50210744568) 与 [公开包首装检查](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/50212802150) 已通过。社区申请提交、维护者合并、npm 公开可下载及第三方目录显示新版是不同状态，不相互替代。

作者本机 DSH 仍为 0.8.5，可直接覆盖安装 0.8.6。真机验收见 [发布记录](../RELEASE_STATUS.md)。
