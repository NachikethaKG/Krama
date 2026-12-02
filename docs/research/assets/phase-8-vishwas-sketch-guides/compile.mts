// R3b: compile each recorded sketch workflow with Krama's tutorial compiler and validate the TutorialSpec.
//
//   node packages/video-exporter/node_modules/tsx/dist/cli.mjs docs/research/assets/phase-8-vishwas-sketch-guides/compile.mts
//
// Writes tutorials/<task>/spec.json and prints scenes, duration and how many scenes have a highlight and a cursor.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { compileWorkflow } from "../../../../packages/tutorial-compiler/src/index.ts";

const here = path.dirname(fileURLToPath(import.meta.url));
for (const task of ["windows", "android", "tv", "tv-2022", "trello"]) {
  const dir = path.join(here, "tutorials", task);
  const workflow = JSON.parse(fs.readFileSync(path.join(dir, "workflow.json"), "utf-8"));
  try {
    const spec = compileWorkflow(workflow); // validates against tutorial-spec.schema.json
    fs.writeFileSync(path.join(dir, "spec.json"), JSON.stringify(spec, null, 2) + "\n");
    const scenes = spec.scenes;
    console.log(
      task,
      `scenes=${scenes.length}`,
      `duration=${(spec.total_duration_ms / 1000).toFixed(1)}s`,
      `highlights=${scenes.filter((s) => s.highlight).length}`,
      `cursors=${scenes.filter((s) => s.cursor).length}`,
    );
  } catch (e) {
    console.log(task, "FAILED", (e as Error).message.slice(0, 400));
  }
}
