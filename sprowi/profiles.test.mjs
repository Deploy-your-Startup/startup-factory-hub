import assert from "node:assert/strict";
import { test } from "node:test";
import { cpSync, mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";

function readYaml(file) {
  const result = spawnSync("yq", ["-o=json", ".", file.pathname], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

test("GIVEN Sprowi role overlays WHEN resolving shared kits THEN all engines and the separate verifier use one runtime and boundary", () => {
  const root = new URL("../", import.meta.url);
  for (const role of ["codex", "claude", "copilot", "opencode", "verifier"]) {
    const file = new URL("sprowi/sandbox/" + role + ".sbxenv.yaml", root);
    const environment = readYaml(file);
    const kits = environment.kits.map((kit) => new URL((kit.source ?? kit) + "/spec.yaml", file));
    assert.ok(kits.some((kit) => kit.pathname === new URL("sandbox/kits/mise/spec.yaml", root).pathname));
    assert.ok(kits.some((kit) => kit.pathname === new URL("sandbox/kits/boundary/spec.yaml", root).pathname));
    const network = kits.flatMap((kit) => readYaml(kit).capabilities)
      .filter((capability) => capability.type === "com.docker.sandbox/network-policy@1");
    const denied = network.flatMap(({ config }) => config.runtime?.deny ?? []);
    if (role === "copilot") {
      const allowed = network.flatMap(({ config }) => config.runtime?.allow ?? []);
      assert.ok(allowed.includes("api.github.com"));
      assert.ok(!denied.includes("api.github.com") && !denied.includes("*.github.com"));
      assert.ok(denied.includes("github.com"));
    } else {
      assert.ok(denied.includes("*.github.com"), role);
    }
    if (role === "verifier") {
      const config = readFileSync(file, "utf8");
      assert.doesNotMatch(config, /secrets:|sprowi-codex|factory-tools/);
      assert.match(readFileSync(new URL("sprowi/sandbox/kits/verifier/spec.yaml", root), "utf8"), /api.openai.com/);
    }
  }
});
