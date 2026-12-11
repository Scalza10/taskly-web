import { ShaderChunk } from "three";
import { expect, test } from "vitest";
import { softFalloff } from "./campKit";

// campKit puts the older point light falloff back into three's shader by replacing one line of it. An update of
// three that rewrites that line would leave the camp in the dark, without an error.
test("three's shader still has the line the camp's light replaces", () => {
  expect(ShaderChunk.lights_pars_begin).toContain("return pow( saturate( 1.0 - lightDistance / cutoffDistance ), decayExponent );");
  expect(softFalloff("another shader")).toBe("another shader");
});
