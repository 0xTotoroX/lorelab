# monitor/

> L2 | 父级: ../AGENTS.md

GUI 的本机只读运行记录适配层，不执行脚本、恢复任务、获取凭据或写入任务状态。

- `__init__.py`：模块入口。
- `records.py`：读取 Soota jobs 与指定 LoreLab 状态目录；白名单投影、状态聚合、错误脱敏与有界执行记录。不把检查点伪装成逐行历史日志。
- `server.py`：仅绑定 127.0.0.1，提供同源 GET API 与前端静态文件；拒绝写入方法和任意文件路径。

不用会创建目录/锁的 `JobStore`、`open_job` 或会验证远端的工作流命令。记录中的 request、正文和产物路径不作为额外文件读取入口。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
