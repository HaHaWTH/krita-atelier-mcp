import test from "node:test";
import assert from "node:assert/strict";
import { makePlayer } from "../src/player.mjs";

test("Play, pause, scrub, step, speed change, auto-stop and restart", () => {
  let cb = null,
    position,
    playing,
    speed = 1200;
  const player = makePlayer(
    15,
    (i) => (position = i),
    (v) => (playing = v),
    () => speed,
    (fn, time) => {
      assert.equal(time, speed);
      assert.equal(cb, null);
      cb = () => {
        cb = null;
        fn();
      };
      return 1;
    },
    () => (cb = null),
  );
  assert.equal(position, 15);
  player.toggle();
  assert.equal(position, 0);
  assert(playing);
  cb();
  cb();
  assert.equal(position, 2);
  speed = 600;
  player.changeSpeed();
  cb();
  assert.equal(position, 3);
  player.toggle();
  assert(!playing && !cb);
  player.step(11);
  player.shift(-1);
  assert.equal(position, 10);
  player.toggle();
  cb();
  player.step(14);
  assert(!playing && !cb);
  player.toggle();
  cb();
  assert.equal(position, 15);
  assert(!playing && !cb);
  player.shift(1);
  assert.equal(position, 15);
  player.toggle();
  assert.equal(position, 0);
  player.shift(-1);
  assert.equal(position, 0);
  assert(!playing && !cb);
});
