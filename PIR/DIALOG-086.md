# PIR 0.8.6 · Dialog-Codex 配置中心

关闭 Dialog、工作台和 PIR MCP 进程，保留 Ollama。将安装包解压到 D:\PIR-Setup 下的新目录，运行外层 Install.cmd。支持原版 0.8.5 和 PIR-085-SolFix。安装前自动备份，外层 Rollback.cmd 可恢复程序。不要把安装包覆盖到运行目录。

在 PowerShell 中进入项目后运行 D:\PIR\Dialog-Codex.cmd，输入 /config 或用 Codex-Config.cmd 直接打开终端菜单。空草稿下管理命令直接回车。普通任务多行输入后另起一行 /send。/color 切换彩色，设置 NO_COLOR 可默认关闭。建议用 Windows Terminal。输出逐行排版，超长行分块，支持 Markdown 标题、加粗、行内代码、列表和围栏代码块。表格和公式保留源码。

## 现有中转站

每次启动回到 default，继承当前 CODEX_HOME 与原有登录。用 /provider 核对当前服务。若原配置是 daw-gateway，不必重新输入 URL 或 Key。在 Dialog 空草稿中逐行执行下列命令即可保存手动选择。

    /map light gpt-6.2-sol
    /map standard gpt-6.2-sol
    /effort light low
    /effort standard medium
    /save
    /models

/preview 任务 加 /send 可本地预览。/map deep auto 取消当前档指定，default 有旧 codex-tiers.json 时继续读取旧绑定。/effort deep auto 恢复默认强度。/backup deep auto 清除本档备用。每次改动记得 /save。普通自动分类仍为 light、standard、deep，/ultra 任务显式选择极深档，默认尝试 xhigh。目录明确不支持时自动强度会降低。手填目录外模型时强度是请求值，实际能力以服务为准。

## 多套服务

    /provider
    /provider official
    /login
    /provider official
    /provider default

official 使用用户目录 .pir-codex-personal 和 ChatGPT 登录。新增服务示例如下，请换成真实地址和已设置好的环境变量名。使用支持 Responses 的服务，PIR 不保存明文 API Key。请在启动前将专用密钥设置到命名环境变量中，切勿直接粘进对话。新配置仅保存在本机。

    /provider add daw https://example.com/v1 DAW_API_KEY
    /provider daw
    /models remote
    /map deep gpt-6.2-astra
    /effort deep high
    /backup deep gpt-6.2-sol
    /save

本地兼容服务可用 /provider add local http://127.0.0.1:1234/v1 - 。只允许回环 HTTP。/config 菜单可管理及删除配置。切换不带入原对话、未保存映射和已测试状态。先 /save，再切换。回到原配置可 /resume。新建配置独立存放在 data/dialog-profiles，不自动复制 MCP、记忆钩子或登录。该功能只影响 Dialog 入口，网页工作台和原生 codex 仍按各自配置运行。多用户同时修改同一配置会以最后保存为准。

## 额度与权限

/models 刷新 CLI 目录并列出手动候选。/models remote 通过已配置的 env_key 和基址访问 GET /models，禁止重定向。只适用于提供目录的服务。目录可见不保证授权。手填 ID 先用 /map，刷新不会丢失。/test-models gpt-6.2-sol medium 在输入 TEST 后启动一次临时 Codex exec，仅要求回答 OK，可能重试、消耗大量额度并加载客户端上下文。网络错误、401、403、404、429 按 CLI 日志尽力区分。验证状态仅限当前窗口和服务，按模型记录，不保证所有强度可用。仅当显式检测主模型返回 403 或 404 且同服务备用检测通过，才对后续任务启用备用。正在执行的任务失败不自动重发，不跨站转发。
