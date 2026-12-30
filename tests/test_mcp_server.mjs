#!/usr/bin/env node

import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import { makePayload, summarize } from "../plugins/ppt-visual-reconstructor/scripts/report.mjs";
import { spawn } from "node:child_process";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const serverPath = path.join(
  root,
  "plugins",
  "ppt-visual-reconstructor",
  "scripts",
  "mcp-server.mjs",
);

const child = spawn(process.execPath, [serverPath], {
  cwd: root,
  stdio: ["pipe", "pipe", "pipe"],
});
const lines = readline.createInterface({ input: child.stdout, crlfDelay: Infinity });
const pending = new Map();
let nextId = 1;
let stderr = "";

child.stderr.on("data", (chunk) => {
  stderr += chunk.toString("utf8");
});

lines.on("line", (line) => {
  const message = JSON.parse(line);
  const waiter = pending.get(message.id);
  if (waiter) {
    pending.delete(message.id);
    waiter.resolve(message);
  }
});

function request(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Timed out waiting for MCP response ${id}. stderr: ${stderr}`));
    }, 30_000);
    pending.set(id, {
      resolve: (value) => {
        clearTimeout(timeout);
        resolve(value);
      },
    });
    child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id, method, params })}\n`);
  });
}

try {
  const initialized = await request("initialize", {
    protocolVersion: "2025-06-18",
    capabilities: {},
    clientInfo: { name: "repository-test", version: "1.0.0" },
  });
  assert.equal(initialized.result.serverInfo.name, "slidetwin-tools");
  assert.equal(initialized.result.serverInfo.version, "0.6.0");

  child.stdin.write(
    `${JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized", params: {} })}\n`,
  );

  const listed = await request("tools/list");
  const names = listed.result.tools.map((tool) => tool.name);
  assert.deepEqual(names, [
    "ppt_environment_status",
    "ppt_probe_powerpoint",
    "ppt_prepare_image_scene",
    "ppt_build_editable_slide",
    "ppt_inspect_powerpoint",
    "ppt_inspect_pptx_structure",
    "ppt_compare_slide",
    "ppt_apply_correction_plan",
  ]);

  const statusResponse = await request("tools/call", {
    name: "ppt_environment_status",
    arguments: {},
  });
  const status = JSON.parse(statusResponse.result.content[0].text);
  assert.equal(status.success, true);
  assert.equal(status.server, "slidetwin-tools");
  assert.equal(status.scripts["prepare_image_scene.py"], true);

  const invalidPathResponse = await request("tools/call", {
    name: "ppt_prepare_image_scene",
    arguments: {
      reference_image_path: "relative-reference.png",
      scene_plan_path: "relative-scene.json",
      output_directory: "relative-output",
    },
  });
  assert.equal(invalidPathResponse.result.isError, true);
  const invalidPath = JSON.parse(invalidPathResponse.result.content[0].text);
  assert.match(invalidPath.error, /absolute path/);

  const rootDir = fs.mkdtempSync(path.join(os.tmpdir(), "slidetwin-test-"));
  try {
    const ref = path.join(rootDir, "reference.png");
    const plan = path.join(rootDir, "scene.json");
    const out = path.join(rootDir, "out");
    const png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
    fs.writeFileSync(ref, Buffer.from(png, "base64"));
    fs.writeFileSync(plan, JSON.stringify({
      schema_version: "1.0", slide: {}, styles: {title: {font: {size_pt: 32}}},
      elements: [{id: "t1", style: "title", text: "同济", box: [0,0,1,1]}],
    }));
    async function prepare(detail) {
      const response = await request("tools/call", {
        name: "ppt_prepare_image_scene",
        arguments: { reference_image_path: ref, scene_plan_path: plan, output_directory: out, detail },
      });
      return JSON.parse(response.result.content[0].text);
    }
    const [first, concurrent] = await Promise.all([prepare("summary"), prepare("summary")]);
    assert(concurrent.success && concurrent.report_path !== first.report_path);
    assert.equal(first.success, true, first.error);
    assert.equal(first.report.element_count, 1);
    assert(!first.execution);
    const original = fs.readFileSync(first.report_path, "utf8");
    const [second, debug] = await Promise.all([prepare("full"), prepare("debug")]);
    assert(second.success && debug.success);
    assert.equal(new Set([first, second, debug].map(r => r.report_path)).size, 3);
    assert.deepEqual(JSON.parse(fs.readFileSync(second.report_path, "utf8")), second.report);
    assert.equal(fs.readFileSync(first.report_path, "utf8"), original);
    assert(debug.execution.stdout.length > 0);
    assert(!(await prepare("invalid")).success);
    fs.writeFileSync(plan, "{}");
    const bad = await prepare("summary");
    assert(!bad.success && bad.error && !bad.execution);
  } finally {
    fs.rmSync(rootDir, { recursive: true, force: true });
  }
  const slides = [{ slide_number: 1, objects: Array.from({length: 80}, (_, i) => ({
    name: "标题-" + i, text: "重复标题示例", address: "1/" + (i+1),
    text_style: { font_size_pt: 18, font_name: "Arial", overflow: i === 75 },
  })) }];
  const report = { success: true, slides };
  const execution = { exit_code: 0, stdout: JSON.stringify(report) };
  const summary = makePayload(report, "report.json", null, execution, "summary");
  assert.equal(summary.report.objects, 80);
  assert.equal(summary.report.issues[0].address, "1/76");
  const manySizes = summarize({slides: [{objects: [{
    font_sizes_hundredth_pt: Array.from({length: 24}, (_, n) => (n + 5) * 100),
  }]}]});
  assert.equal(manySizes.sizes_pt.at(-1), 28);
  assert.equal(manySizes.omitted_size_count, 8);
  const pair = {box:[80,80,64,64], crop:[32,32,192,192]};
  assert.deepEqual(summarize({review_regions: [{box:[0,0,64,64]},pair], review_samples:[pair]}).review_regions,
    [{box:pair.box}]);
  assert.deepEqual(summarize({ warnings: Array(80).fill("problem") }).warning_count, 80);
  assert(!makePayload(null, "report.json", null, execution, "summary").success);
  assert(!makePayload({success:false}, "report.json", null, execution, "summary").success);
  const before = JSON.stringify({report, execution}).length;
  const after = JSON.stringify(summary).length;
  assert(after < before / 10);
  console.log("Synthetic 80-object inspection response (characters):", before, "to", after);
  console.log("MCP server protocol test passed");
} finally {
  child.stdin.end();
}
