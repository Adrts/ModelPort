#!/usr/bin/env node
import { startServer } from "../src/server/app.mjs";

const args = process.argv.slice(2);
function flag(name) {
  return args.includes(name);
}
function value(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}

const port = Number(value("--port", process.env.AMC_PORT || 3789));
const open = flag("--open") || process.env.AMC_OPEN === "1";
if (flag("--offline")) process.env.AMC_OFFLINE = "1";

startServer({ port, open })
  .then((instance) => {
    const shutdown = async () => {
      console.log("\n正在关闭 ModelPort…");
      await instance.close();
      process.exit(0);
    };
    process.on("SIGINT", shutdown);
    process.on("SIGTERM", shutdown);
  })
  .catch((error) => {
    console.error(`ModelPort 启动失败：${error.stack || error.message}`);
    process.exit(1);
  });
