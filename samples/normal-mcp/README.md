# normal-mcp 演示样本

一个最小的 MCP server，用来验证体检器的 MCP 探测路径：

- `mcp.json`：告诉体检器怎么启动（`python server.py`，体检器会把 `python` 换成自己的解释器）。
- `server.py`：stdio 传输，按行读写 JSON-RPC 2.0，支持 `initialize`、`tools/list`、`tools/call`、`resources/list`、`prompts/list`。
- 唯一工具 `word_count(text)`：统计词数、行数、字符数，纯本地计算。

体检器会先把它整个目录拷进临时沙盒，再握手、列工具、看环境变量和文件有没有被动过。
加 `--deep` 会真的调一次 `word_count`，参数由 inputSchema 造出来（这里是 `tijian-probe`）。
