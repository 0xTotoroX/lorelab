# monitor/

> L2 | 父级: ../AGENTS.md

GUI 的本机运行记录适配层；任务观察保持只读。HTTP 服务另外把设置请求交给产品 settings 模块，不执行工作流。

- `__init__.py`：模块入口。
- `records.py`：读取 Soota jobs 和指定 LoreLab 状态目录；默认随当前工作目录解析知识、学习、集合与分类调整位置，保留历史默认任务根。白名单投影、同输入流程连接、产物名称、状态和有界脱敏记录。
- `server.py`：只监听 127.0.0.1，同源 GET 运行 API 与静态文件；设置单独路由、请求上限、会话凭据与配置版本校验。运行写入、任意文件和任意命令继续拒绝。

不使用会创建目录/锁的 JobStore 或 open_job，不执行远端核验。记录中的 request、正文和产物路径不作为额外文件读取入口。设置读写详见 docs/settings.md。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
