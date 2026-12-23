# PIR 0.8.5 · 自动分配 Codex 新任务

## 模型目录与分档

路由台选「Codex · 订阅」→「刷新模型」，展开模型来源查看 CLI 路径、版本和自动分档。Dialog-Codex 空草稿输入 /models 即可刷新并查看列表，无需 /send。此操作可联网更新目录，不提交推理任务。路由台使用 ChatGPT 登录，Dialog 使用项目提供商。终端 /model 中的 current 仅代表该会话，目录默认也不等于 PIR 自动选择。

Windows 优先按 PATH 找到 codex.exe 或标准 npm 安装，再查固定路径。PowerShell 自定义别名不会跟随。ChatGPT 默认环境会查询同一 CLI 的 debug models，只有 visibility 为 list 的有效名称才纳入候选。旧版命令不可用时，可使用同版本 5 分钟内覆盖全部原候选的较完整目录缓存，或回到 app-server 的 model/list。使用自定义提供商时，动态对话沿用该提供商的 model/list。目录不能证明额度或调用权限。PIR 不读取 auth.json。

轻量按 Mini、Luna、Sol 顺序匹配，常规优先 Sol，深入优先 Astra。同系列比较主次版本号，优先新版。思考强度优先 low、medium、high，以该模型实际支持为准。手动选项、窗口 /map 和原有 data/codex-tiers.json 绑定按各自入口优先，不会被升级覆盖。若 /models 已列出 gpt-6.3-astra，可输入 /map deep gpt-6.3-astra 仅覆盖本窗口。/map deep auto 取消临时覆盖，仍保留文件中的绑定。

若与终端不一致，在同一 Windows 用户、同一项目目录运行 Get-Command codex -All 和 codex --version，检查 CLI 路径、版本、CODEX_HOME、提供商和登录情况。原生 Codex 打开 /model 后重启 PIR 再刷新。请勿分享凭据、完整缓存或登录文件。

## 0.8.5 快速开始

从单独的解压目录运行外层 Install.cmd。重启工作台后，在知识库导入 DOCX、XLSX、PPTX、CSV 或 TSV。路由台可以选择资料优先和 Codex 订阅，可设置公网 HTTPS 或局域网 HTTP 中转站。导入初始默认 L3，可调整。请阅读[操作示例、隐私和接口限制](WORKBENCH.md)。

## 0.7.1 多行动态对话

从 0.8.4、0.8.3、0.8.2、0.8.1、0.8.0、0.7.1、0.7.0 或 0.6.1 升级时请退出工作台与相关客户端，在单独解压目录运行 Install.cmd，保留原授权。运行 Check-Dialog.cmd 做本地自检。进入项目目录后运行 D:\PIR\Dialog-Codex.cmd。默认回车换行，整段粘贴后在新的一行输入 /send 再按回车，一次性提交。单独输入 /cancel 可丢弃草稿。空草稿时 /resume 恢复最近会话，/single 切到单行，/multi 恢复多行。详见 [动态对话与验收](DIALOG.md)。

## 快速开始

适用于 Windows 原生 Codex CLI。已装 0.6.0 时，退出 PIR 工作台和使用它的 Codex，解压到独立目录，例如 D:\PIR-Setup，运行外层 Install.cmd。保留既有模型、记忆、MCP 授权与钩子，无需断开重新连接。程序文件有本地修改时安装器会停止，不要强制覆盖。

1. 如果本机路由服务尚未启动，运行 D:\PIR\Router-Model.cmd。保持服务窗口打开。在「模型与数据 → 本机模型」确保已选择分档模型，例如 qwen3:1.7b，并开启混合或小模型优先。启动器只连接本机 127.0.0.1 的 11439 端口。
2. 在可信项目目录打开 PowerShell，执行下面两行。已绑定此目录的主动记忆可以照常使用。

    Set-Location D:\Dev\PIR-Test
    D:\PIR\Preview-Codex.cmd

3. 输入单行任务，例如「为日期解析函数补上单元测试」。预览只在本地分类，再由 Codex 读取模型目录，不把任务交给 Codex。模型发现可能加载项目配置、服务并联网。确认结果合适后，在同一目录执行下行命令。

    D:\PIR\Auto-Codex.cmd

4. 看清窗口中的工作目录。**输入任务后按回车即交给 Codex，可能消耗你的账号额度。** 输入留空取消。无需再选档、粘贴或确认发送。Codex 本身的登录、项目授权和工具审批继续生效。请勿在任务里粘贴凭据。命令行参数可能对本机进程检查工具可见。

想重复使用短命令，可在当前 PowerShell 窗口运行以下函数，之后输入 Start-PirCodex 即可。

    function Start-PirCodex { & 'D:\PIR\Auto-Codex.cmd' }

请在启动器询问时输入任务。两个批处理都不从命令行读取任务参数，避免由 cmd.exe 解析正文。直接双击将优先列出已启用且授权有效的绑定目录，没有可选项时提示输入绝对路径。更推荐从目标目录启动。目录无需绑定即可分配任务，自动记忆仍然需要单独绑定和信任钩子。请不要在 PIR 私有目录或 Codex 配置目录里运行任务。

## 如何选模型

每次调用启动一个新的交互式会话，首条任务自动分配。后续对话沿用该会话设置。需要重新判断下一个独立任务时再次运行 Auto-Codex.cmd。直接执行官方 codex 不触发本分配器。原版 Codex.cmd 保留手动预览、改档和确认。

两个新入口都会显式调用你启用的本机小模型，即使通常使用混合策略，也会咨询小模型。不会改动全局设置。本机模型只返回难度，PIR 保留复杂任务及代码验证的最低档保护。PIR 根据当前 Codex 服务商的模型列表选用模型和推理强度。轻量优先 Mini，其次 Luna、Sol，优先 low。常规优先 Sol 和 medium。深入优先 Astra 和 high。仅使用列出的可用强度，没有匹配的强度时沿用该模型默认值。多个档位可能使用同一个模型。

若有指定的模型，在原来的 Codex.cmd 输入常规任务和目录，在档位菜单选 M，绑定相应档位并保存。可多次选 M。完成后输入 Q 退出。绑定保存在本机 data/codex-tiers.json，自动分配会优先采用。账号模型名单可能变化，列表也可能有缓存。若列表缺失、绑定失效或没有匹配的系列，新入口会停止，不会偷偷换成其他模型。

## 失败与隐私

- 本机模型未启用、无响应、返回不确定、任务超过 3000 个 UTF-8 字节、命中常见凭据格式或以斜杠开头时，两个入口都停止。可使用 Codex.cmd 手动处理。本地查询 /local、/find、/recall 仍由 Codex.cmd 提供。
- 本机模型仅接收任务正文和分类指令。PIR 不把整库交给路由模型。启动 Codex 后会按该目录的配置处理第一条任务。已启用的主动记忆可能附加项目摘录。#no-pir 仅跳过本轮 PIR 主动记忆，任务仍会提交到 Codex。
- 运行内置自动分配不需要另配 OpenAI API Key，沿用现有 CLI 登录和模型服务商。若你单独给 CLI 配置了其他提供商，则按该提供商的权限和计费执行。DeepSeek 预算不约束 Codex。实际额度取决于所选模型、推理量、工具和会话长度。
- 自动入口只发起一次 CLI 启动。若退出异常，PIR 不重发，客户端自身联网重试由客户端处理。看到目标模型表示请求的设置，实际执行请在 Codex 会话里核对。
- 回到 0.6.0 或 0.6.1 可直接运行外层 Rollback.cmd 并保留原钩子。退到更早版本前请先用 Automation.cmd 选 2 移除钩子和绑定。回退不会恢复旧数据库。
- 验证脚本见 test_codex_auto.py 和 qa/check_codex_handoff.py。后者是面向 Linux 的开发测试，使用临时目录、模拟分类器和回环地址的模拟模型服务，需已安装 Codex CLI 及 pexpect。不会使用个人 Codex 登录。官方接口说明见 [Codex App Server](https://developers.openai.com/codex/app-server/)。
