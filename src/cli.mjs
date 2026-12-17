#!/usr/bin/env node
import { startStdioServer } from "./server/rpc.mjs";

const args = process.argv.slice(2);
const backend = args.includes("--backend") || process.env.AMC_BACKEND === "1";

if (!backend) {
  console.error("ModelPort 桌面版通过本机进程管道（stdio）与 Node 后端通信，不再提供网络服务。");
  console.error("请使用 start.cmd / start.ps1 / start.sh 或 python src/frontend/modelport.py 启动。");
  console.error("调试后端可运行：node src/cli.mjs --backend");
  process.exit(2);
}

try {
  await startStdioServer();
} catch (error) {
  console.error(`ModelPort 启动失败：${error?.stack || error?.message || error}`);
  process.exit(1);
}
