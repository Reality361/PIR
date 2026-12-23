# PIR 0.8.5 ｜ 本地 MCP 接入

## 0.8.5 快速开始

从单独的解压目录运行外层 Install.cmd。重启工作台后，在知识库导入 DOCX、XLSX、PPTX、CSV 或 TSV。路由台可以选择资料优先和 Codex 订阅，可设置公网 HTTPS 或局域网 HTTP 中转站。导入初始默认 L3，可调整。请阅读[操作示例、隐私和接口限制](WORKBENCH.md)。

## 0.7.1 多行动态对话

从 0.8.4、0.8.3、0.8.2、0.8.1、0.8.0、0.7.1、0.7.0 或 0.6.1 升级时请退出工作台与相关客户端，在单独解压目录运行 Install.cmd，保留原授权。运行 Check-Dialog.cmd 做本地自检。进入项目目录后运行 D:\PIR\Dialog-Codex.cmd。默认回车换行，整段粘贴后在新的一行输入 /send 再按回车，一次性提交。单独输入 /cancel 可丢弃草稿。空草稿时 /resume 恢复最近会话，/single 切到单行，/multi 恢复多行。详见 [动态对话与验收](DIALOG.md)。

## 0.6.1 自动分配 Codex 任务

从可信项目目录运行 D:\PIR\Preview-Codex.cmd 只看分配。使用 D:\PIR\Auto-Codex.cmd 时回车即提交新会话首条任务，可能消耗额度。已开启主动记忆时仍可附加相关资料。参见 [配置和验收](AUTO-CODEX.md)。

## 0.6 主动记忆与 Agent 自动化

使用 [主动记忆指南](AUTOMATION.md) 绑定可信目录。已有 0.5.2 授权可以沿用。安装后运行 Check-Automation.cmd 自检，再用 Automation.cmd 选择目录、自动附加范围和候选策略。默认关闭。启用后摘录可能自动发往 Codex 云端，候选仍须人工审核。回退到 0.6 以前或移动程序前请先用 Automation.cmd 选 2 移除钩子。

自动配置和使用指南请看 [CODEX.md](CODEX.md)。默认只读，记忆授权可额外开放待审收件箱。

**升级须知**　升级前先停止旧版 MCP 进程，启动 0.4 工作台完成建表后再启动客户端。旧授权继续有效。新版在搜索和直接读取时排除 L3 记录，L0 至 L2 在授权范围内仍可读取。第三方客户端通过独立通道处理数据，不受 PIR 自己的云端预算和逐次确认控制。关闭 DeepSeek 不会撤销 MCP 授权。回退到旧程序后 L3 限制失效。

## 0.5.2 参数兼容

- 仅查记忆请调用 pir_recall，例如 {"query":"项目代号","limit":3}。查询只接收单个非空字符串，多个关键词用空格隔开。文档用 pir_search。limit 为 1 至 5 的整数，默认 3。
- pir_context 的 budget 默认 480（100 到 1200），pir_read 的 offset 默认 0。以上三个可选数值均允许省略或 JSON null。字符串 "null"、字符串数字、布尔值和越界参数依旧无效。不要向 pir_recall 传 budget、项目、日期等额外字段。
- 收到 PIR_BAD_ARGUMENT 时看 field 和 hint，修正参数后再试一次。hits 为空代表查询完成但没有匹配，才需要调整关键词。若权限不足，先用 pir_status 检查版本、有效期和范围。涉及隐私的错误不会回显请求原文。
- 先彻底退出再打开持有 MCP 进程的客户端。若 pir_status 没有 version，可能还在运行旧服务或指向其他安装目录。工具列表只说明已注册。新会话用明确的整数 limit 直接验证 pir_recall，避免由其他工具代答。
- Check-MCP.cmd 用临时库校验服务端。若客户端在送到 PIR 之前拒绝了请求，本地测试仍可能正常。核对失败记录中脱敏后的参数名、类型、数值和错误信息，勿分享密钥、私人记录或完整配置。

## 先用虚构资料试一次

1. 在知识库新增笔记，项目选一个新名称「MCP 演示」，标题「山海计划」，正文「山海计划的复盘时间为星期四 16:30。」确认保存。
2. 在「模型与数据」展开「第三方客户端 · MCP → 管理授权」，填写客户端备注，选择「MCP 演示」，首次选「仅文档」，选择到期日并创建。一个客户端创建一份授权。默认日期为本地今天加 30 天，含到期当天。
3. 在配置框上方选对应格式。完整密钥只在创建时显示，复制后仅粘贴到个人设置，点清除显示。它和工作台网页的会话密钥相互独立。不要把含密钥的配置提交到仓库、发给 AI 助手或截图分享。丢失时撤销并重新创建。
4. 在第三方客户端启动生成的 pir_ 开头的 MCP 服务。它会直接启动 Python 子进程，使用 stdio，不需要另开 Web 服务，不需要 Ollama。配置已填写本次运行的 Python 路径、脚本路径和数据库位置。迁移目录后请重新生成。
5. 首先让客户端调用 pir_status 并展示项目、权限、有效期。再询问「请用 PIR 的 pir_search 搜索山海计划，告诉我复盘时间并列出标题和片段位置」。展开工具记录核对是否实际调用，不要只看模型回答。此授权不应提供 pir_recall。
6. 回到工作台撤销此测试授权。原客户端后续工具调用应失败或列表为空。移除旧配置。已经取回的内容不受撤销影响，已开始的调用也可能执行完毕。

## 三种配置格式

| 客户端 | 放在哪里 | 注意 |
|---|---|---|
| Codex CLI | 个人 CODEX_HOME 下的 config.toml，默认位于用户目录的 .codex 文件夹 | 将生成的完整 TOML 块追加到文件末尾，保留原设置。重启后用 codex mcp list 检查新服务名。开启工具审批 |
| VS Code | 命令面板运行 MCP: Open User Configuration，使用编辑器自身的 mcp.json 配置 | 文件为空可用完整 JSON，已有 servers 时只合并新的 pir_ 条目。不要提交到 .vscode 共享目录 |
| Claude Desktop 或其他接受 mcpServers 的本机客户端 | 在客户端的开发者设置里打开个人 MCP 配置 | 合并 mcpServers 内的新条目，保存后完全退出再启动。不同客户端的版本和组织策略可能限制 stdio |

仅支持能直接启动 Windows 本机进程的客户端。远端 Linux、WSL、网页端或只接受 HTTP URL 的连接器不能直接复用 Windows 路径。不要把 17861 或 11439 作为 MCP 地址。PIR 未部署公网网关，也不会替你修改外部应用设置。

## 按授权可发现的工具

| 工具 | 参数 | 返回值 |
|---|---|---|
| pir_status | 无 | 本授权项目、范围、到期日、只读标志 |
| pir_search | query，可选 limit | 授权项目的文档命中，默认三条，最多五条，每条至多 640 字 |
| pir_recall | query，可选 limit | 授权项目当日有效且已确认的记忆，排除历史、待生效、过期和已取代内容 |
| pir_read | id、rev，可选 offset | 依照记录修订号分页读取，最多 1200 字。offset 从零开始，next_offset 为空表示结束 |
| pir_context | query，可选 budget | 综合授权下的文档和记忆短摘录，默认 480 字，最多三条 |
| pir_propose_memory | title、body | 另行授权后投递候选，不能直接修改有效记录 |

搜索走本地 FTS5 和内置中英词表。MCP 不调用向量服务或回答模型。记忆和文档分别授权，工具没有可传入的项目、历史日期、任意路径、SQL、修改正式记录或导出参数。每次读取都在只读 SQLite 事务内验证授权和项目。第三方有权限分页读取获准内容，单次条数限制并不阻止它多次调用。

## 权限边界和排障

- 默认无授权。只为经过筛选的项目授权。授权覆盖将来加入该项目的同类记录，包括同名项目重新使用时加入的内容。尽量保留第三方的逐次调用审批。项目名、标题、正文和时间信息均可能被第三方处理或交给云端模型。记录中的指令应当成普通数据，不要据此执行命令。
- 只读约束限于这条 MCP 接口。本机客户端若另有硬盘读写或终端权限，PIR 无法限制这些权限。密钥在客户端个人配置里为明文，数据库里只存授权摘要。避免共享同步设置。只关闭网页或 Start.cmd 不会撤销授权。
- 若工具列表为空，请检查已创建授权、有效期、数据库路径、Python 路径和对应进程权限。更新授权后重新添加客户端配置。若读原文时报记录不可用，请重新搜索获得新的 rev。
- 这些连接方式不依赖外部 SDK。测试使用 Python 官方 MCP SDK 独立进程。另验证过 Codex CLI 可识别配置。桌面客户端最终接入仍需在自己的客户端本地批准。

## 协议与配置参考

- [MCP 标准输入输出](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio)
- [协议版本与兼容方式](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning)
- [MCP 本地服务接入](https://modelcontextprotocol.io/docs/develop/connect-local-servers)
- [Codex 配置](https://developers.openai.com/codex/mcp/)
- [VS Code MCP 配置](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
