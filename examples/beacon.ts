/** Beacon. An original geometric seascape built entirely from editable Krita layers. */
import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { Client } from "./client.ts";
import { root, type Args } from "../src/bridge.ts";
import { exportReplay } from "../src/replay-core.ts";
import { version } from "../src/version.ts";

const client = new Client();
const file = "studies/Beacon-" + Date.now();
const ink = "#102637",
  rock = "#17384C",
  blue = "#24546A",
  fog = "#688799",
  rose = "#B16C72",
  red = "#D95342",
  orange = "#FA814B",
  gold = "#FFB767",
  cream = "#FFE5AF",
  light = "#FFF7D7";
const box = (color: string, ...rect: number[]) => ({ color, rect, fill: true });
const dot = (color: string, x: number, y: number, size: number) => ({ color, dot: [x, y], size });
const shape = (color: string, path: string) => ({ color, path, fill: true });
const polygon = (color: string, ...xy: number[]) => shape(color, "M" + xy.join(" ") + " Z");
const taper = (color: string, size: number, path: string, width = [0, 1, 0.7, 0]) => ({
  color,
  size,
  path,
  width,
});
const run = (color: string, x: number, y: number, length: number, size: number) =>
  taper(color, size, [x, y, x + length * 0.42, y - 1, x + length, y].join(" "));
let seed = 2408;
const rand = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
const hash = (png: Buffer) => createHash("sha256").update(png).digest("hex");
function pine(x: number, y: number, h: number, color: string) {
  const pts = [x - 0.015 * h, y];
  for (const dir of [-1, 1]) {
    const edge = [];
    for (let j = 0; j < 7; j++) {
      const a = 0.08 + j * 0.119;
      const w = dir * h * (0.19 - a * 0.16) * (0.76 + 0.42 * rand());
      edge.push(
        [x + w * 0.38, y - h * a],
        [x + w, y - h * (a - 0.07 * rand())],
        [x + w * 0.52, y - h * (a + 0.095)],
      );
    }
    if (dir === 1) edge.reverse();
    pts.push(...edge.flat());
    if (dir === -1) pts.push(x + h * 0.03, y - h);
  }
  return polygon(color, ...pts, x + h * 0.015, y);
}

try {
  await client.start();
  const state = await client.tool("studio_state");
  assert.equal(state.atelier, version, "Run the matching Krita plugin before painting.");
  assert(!state.busy && !state.paused);
  const brush = "b) Basic-1";
  const { presets } = await client.tool("brushes", { query: brush });
  assert(presets.includes(brush), "Enable the Basic-1 brush preset.");
  const { doc } = await client.tool("canvas", {
    action: "new",
    title: "Beacon",
    width: 1440,
    height: 900,
  });
  const op = (name: string, args: Args) => client.tool(name, { doc, ...args });
  await op("palette", {
    action: "set",
    colors: { ink, rock, blue, fog, rose, red, orange, gold, cream, light },
  });
  let count = 0,
    layers = 0;
  async function stage(layer: string, strokes: Args[]) {
    await op("layers", { action: "ensure", layer });
    const result = await op("paint", { layer, brush, strokes, record_frame: true, fast: true });
    assert.equal(result.completed, strokes.length);
    count += result.completed;
    layers++;
    console.log(String(layers).padStart(2, "0"), layer, result.completed);
  }
  await op("effects", {
    action: "gradient",
    layer: "/",
    name: "Twilight",
    from: [0, 0],
    to: [0, 900],
    stops: [
      { at: 0, color: "#15374F" },
      { at: 0.24, color: "#558894" },
      { at: 0.45, color: "#F59879" },
      { at: 0.558, color: "#FFD391" },
      { at: 0.56, color: "#68B3B1" },
      { at: 0.76, color: "#187887" },
      { at: 1, color: "#12374C" },
    ],
  });
  await stage("Distance/Sun", [
    { ...dot(orange, 972, 352, 363), opacity: 0.15 },
    { ...dot(gold, 972, 352, 333), opacity: 0.24 },
    dot(light, 972, 352, 307),
  ]);
  await stage("Distance/Westerlies", [
    shape("#39667B", "M0 88 Q123 83 148 108 Q180 105 203 121 Q242 119 354 153 L0 124 Z"),
    taper("#E4A184", 10, "M2 122 Q202 136 394 157"),
    shape("#EFA184", "M1440 189 Q1324 150 1264 190 Q1233 179 1205 206 Q1154 214 1079 232 L1440 213 Z"),
    shape("#FFD19A", "M1440 207 Q1231 222 1041 236 L1440 215 Z"),
    taper(cream, 3, "M1223 217 Q1045 245 849 249"),
    shape("#F9AC86", "M0 244 Q35 211 116 244 Q155 227 212 269 L497 308 L0 278 Z"),
    shape("#FFCCA0", "M0 270 Q386 302 643 328 Q326 310 0 285 Z"),
    taper(cream, 4, "M661 319 Q762 321 910 343"),
    shape("#F6A882", "M1440 304 L1234 324 Q1194 298 1131 343 L993 356 L1440 341 Z"),
    taper(cream, 7, "M951 363 Q1186 345 1440 341"),
    taper(cream, 5, "M611 387 Q739 390 856 399"),
    run("#FAC090", 681, 423, 240, 7),
    run("#F7AB7F", 1062, 400, 253, 8),
  ]);
  await stage("Distance/Islands", [
    shape(rose, "M0 358 L107 385 144 375 292 428 421 421 610 461 652 455 792 502 0 502 Z"),
    shape(
      "#AD767F",
      "M961 503 L1047 466 1101 462 1174 435 1196 441 1315 407 1361 388 1440 390 1440 505 Z",
    ),
    shape("#705F76", "M1074 504 L1146 481 1203 485 1320 437 1356 435 1440 405 1440 509 Z"),
    polygon(blue, 1216, 503, 1288, 485, 1302, 468, 1349, 469, 1440, 434, 1440, 505),
    polygon(fog, 790, 504, 824, 492, 846, 495, 863, 488, 915, 504),
    box(cream, 0, 501, 1440, 3),
  ]);
  const surf: Args[] = [];
  for (let i = 0; i < 102; i++) {
    const t = rand(),
      x = rand() * 1380;
    surf.push(
      run(
        i % 3 ? "#61B0B0" : blue,
        x,
        512 + t * 380,
        (26 + rand() * 131) * (t + 0.38),
        1.8 + t * rand() * 9,
      ),
    );
  }
  for (let i = 0; i < 85; i++) {
    const t = (i + 0.4) / 86,
      reach = 75 + 128 * t;
    const w = (rand() * 0.85 + 0.14) * (140 - t * 62);
    surf.push(
      run(
        i % 4 ? (i % 3 ? cream : gold) : light,
        974 - w / 2 + (rand() - 0.5) * reach * 2,
        507 + t * t * 365,
        w,
        2 + rand() * 6,
      ),
    );
  }
  await stage("Water/Afterglow", surf);
  await stage("Water/Breakers", [
    shape(blue, "M0 610 Q301 574 635 625 L705 634 341 670 0 690 Z"),
    shape(rock, "M0 604 L380 590 611 608 735 654 614 653 501 673 308 660 0 730 Z"),
    shape(
      "#70C6BA",
      "M0 721 Q225 696 335 703 L516 682 474 696 684 671 Q564 708 378 720 L435 713 0 771 Z",
    ),
    shape(
      "#B7DEC8",
      "M311 729 Q501 718 559 694 Q659 675 697 656 L681 675 826 656 Q781 675 521 711 L572 705 Z",
    ),
    taper(cream, 6, "M673 658 Q815 646 751 641 Q729 639 723 635"),
    shape(rock, "M1440 704 Q1200 736 1142 743 L1175 743 Q925 768 702 780 L967 785 Q1297 775 1440 742 Z"),
    taper("#96D4BF", 9, "M1060 743 Q1257 739 1440 693"),
    taper(cream, 4, "M1243 713 Q1313 710 1440 683"),
    shape("#1D5367", "M1440 784 L895 875 Q1071 855 1258 846 L1440 818 Z"),
    taper("#73B9B0", 8, "M714 867 Q1170 854 1384 789"),
  ]);
  await stage("Water/Under sail", [
    polygon(rock, 1129, 583, 1221, 582, 1201, 595, 1146, 595),
    box(ink, 1174, 494, 3, 91),
    shape(cream, "M1170 507 L1170 578 1122 578 Q1153 553 1170 507 Z"),
    shape(light, "M1182 526 Q1197 558 1221 577 L1182 577 Z"),
    polygon(red, 1175, 494, 1152, 498, 1175, 503),
    run(cream, 1094, 596, 148, 3),
    run(blue, 1130, 603, 97, 5),
    run(cream, 1151, 609, 48, 3),
    run(cream, 1150, 617, 30, 3),
  ]);
  const forest: Args[] = [shape(blue, "M0 386 L82 416 160 404 281 472 342 464 429 497 0 544 Z")];
  for (let i = 0; i < 23; i++) {
    const x = 7 + i * 14;
    forest.push(pine(x, 408 + x * 0.25, 39 + rand() * 97, blue));
  }
  await stage("Headland/Spruce", forest);
  await stage("Headland/Basalt", [
    shape(
      ink,
      "M0 464 L213 443 297 466 340 444 437 450 570 439 672 484 657 524 706 594 699 605 760 631 668 636 626 649 535 626 425 642 363 690 183 695 0 781 Z",
    ),
    shape(
      blue,
      "M0 456 L152 460 237 485 343 447 560 439 673 484 652 523 593 504 565 531 492 511 478 562 418 537 397 562 239 518 0 556 Z",
    ),
    polygon("#A56159", 571, 460, 673, 484, 657, 524, 615, 511, 630, 500, 596, 497),
    polygon("#E08255", 652, 514, 713, 599, 691, 583, 680, 566, 687, 594, 644, 550),
    polygon(rock, 595, 510, 644, 529, 673, 597, 631, 558, 605, 605, 579, 571),
    polygon(blue, 628, 605, 648, 572, 677, 595, 684, 616, 709, 600, 761, 631, 667, 625),
    polygon(rose, 708, 599, 761, 631, 739, 628, 707, 608),
    polygon(rock, 416, 607, 439, 560, 493, 589, 513, 529, 562, 596, 557, 616, 525, 610, 494, 626),
    polygon(rock, 2, 599, 295, 526, 339, 554, 224, 559, 140, 619, 307, 585, 366, 615, 298, 639, 0, 708),
    polygon(blue, 189, 676, 292, 627, 322, 639, 310, 660, 379, 638, 402, 650, 354, 681),
    shape(
      "#56837A",
      "M0 433 Q180 451 223 438 Q381 431 455 425 Q594 409 675 487 L550 455 503 470 405 451 387 471 298 464 234 483 0 478 Z",
    ),
    shape("#F49555", "M267 444 Q497 403 583 436 L672 483 569 447 543 450 488 435 Z"),
  ]);
  await stage("Station/Keepers cottage", [
    box(cream, 475, 376, 116, 58),
    polygon(rock, 467, 375, 503, 347, 537, 378, 537, 438, 459, 438),
    polygon(red, 501, 347, 561, 347, 602, 382, 531, 382),
    polygon(orange, 502, 347, 560, 347, 566, 352, 506, 352),
    box(ink, 558, 355, 10, 21),
    box(orange, 567, 353, 5, 22),
    box(ink, 555, 349, 20, 6),
    box(rose, 537, 382, 54, 6),
    box(ink, 542, 398, 11, 34),
    box(rose, 569, 396, 15, 18),
    box(orange, 571, 398, 10, 13),
    box(gold, 570, 399, 4, 12),
    box(ink, 510, 393, 15, 17),
    box(gold, 513, 396, 9, 10),
  ]);
  await stage("Station/Tower", [
    polygon(cream, 388, 220, 466, 220, 494, 442, 359, 442),
    shape("#92ACAD", "M388 219 L439 220 Q420 325 437 442 L358 442 Z"),
    shape(blue, "M388 220 L411 220 Q392 335 398 442 L358 442 Z"),
    polygon(rock, 387, 223, 469, 223, 471, 243, 384, 254),
    polygon(red, 380, 290, 474, 290, 482, 345, 372, 345),
    polygon("#943D47", 380, 290, 432, 290, 431, 345, 372, 345),
    polygon("#582F40", 380, 290, 402, 290, 399, 345, 372, 345),
    polygon(gold, 464, 239, 469, 237, 496, 443, 488, 443),
    box(rock, 349, 437, 148, 10),
    box(orange, 437, 436, 62, 9),
    box(ink, 418, 395, 21, 43),
    dot(ink, 428.5, 395, 21),
    box(gold, 436, 399, 3, 36),
    box(ink, 425, 261, 10, 19),
    box(ink, 425, 310, 10, 18),
    box(ink, 425, 354, 10, 18),
    box(orange, 432, 263, 3, 15),
    box(cream, 432, 311, 3, 15),
    box(orange, 432, 356, 3, 15),
  ]);
  const rail: Args[] = [
    polygon(rock, 361, 208, 493, 208, 471, 232, 386, 232),
    polygon(rose, 430, 211, 493, 211, 475, 229, 430, 229),
    box(ink, 355, 204, 143, 9),
    box(orange, 439, 205, 60, 5),
    box(ink, 394, 140, 67, 65),
    box(orange, 402, 150, 53, 45),
    box(gold, 411, 150, 33, 45),
    box(light, 427, 150, 5, 44),
    box(ink, 414, 143, 4, 59),
    box(ink, 440, 143, 4, 59),
    polygon(ink, 381, 146, 393, 133, 425, 110, 458, 132, 473, 146),
    polygon(red, 426, 109, 458, 131, 474, 146, 433, 143),
    polygon(gold, 425, 109, 466, 133, 474, 145, 448, 125),
    box(ink, 425, 75, 4, 43),
    dot(ink, 427, 106, 12),
    box(ink, 357, 179, 140, 3),
  ];
  for (let x = 358; x < 500; x += 17) rail.push(box(ink, x, 179, 3, 28));
  rail.push(box(ink, 494, 179, 3, 28), box(cream, 461, 179, 36, 1.5));
  await stage("Station/Lantern", rail);
  const front: Args[] = [
    shape(rock, "M0 394 L113 429 217 418 270 448 353 454 445 491 337 480 119 542 0 541 Z"),
  ];
  for (let i = 0; i < 21; i++) {
    const x = 15 + i * 16;
    front.push(pine(x, 446 + x * 0.14, 45 + (327 - x) * (0.14 + rand() * 0.56), i < 16 ? ink : rock));
  }
  front.push(shape(ink, "M0 454 L214 434 340 469 390 460 452 491 393 485 361 499 0 554 Z"));
  await stage("Headland/Near trees", front);
  await stage("Foreground/Spindrift", [
    shape(
      "#67BCB1",
      "M0 785 Q219 723 393 720 L286 755 Q440 739 515 754 L810 723 Q677 755 458 777 L532 775 0 875 Z",
    ),
    taper("#DEEDD1", 14, "M280 759 Q411 731 557 748 Q712 733 792 727"),
    shape(
      blue,
      "M0 772 L188 749 275 712 305 719 330 700 427 697 476 719 525 727 444 728 300 751 171 822 0 880 Z",
    ),
    shape(
      ink,
      "M0 772 L126 768 202 750 224 764 374 712 399 721 427 702 475 725 437 743 350 742 287 774 337 811 550 799 652 823 687 848 550 839 470 862 119 879 0 900 Z",
    ),
    polygon(rock, 451, 809, 587, 785, 650, 824, 597, 808, 536, 828),
    run(cream, 483, 839, 240, 5),
    run("#93D4C4", 601, 857, 155, 8),
    shape(ink, "M0 805 L154 773 185 795 274 755 388 798 495 837 508 872 767 897 772 910 0 910 Z"),
    shape(rock, "M0 844 L158 774 179 794 129 839 294 800 340 826 250 819 81 900 0 900 Z"),
    shape(ink, "M1087 900 L1239 870 1293 827 1343 834 1440 790 1440 900 Z"),
    polygon(blue, 1239, 868, 1294, 822, 1348, 831, 1420, 798, 1346, 844, 1302, 835),
    run("#94D7C0", 991, 885, 258, 5),
  ]);
  const sprays: Args[] = [];
  for (let i = 0; i < 48; i++) {
    const t = rand();
    sprays.push(
      dot(i % 4 ? "#96D6C0" : cream, 370 + t * 189, 734 - t * 24 - rand() ** 2 * 28, rand() * 5 + 1),
    );
  }
  for (let i = 0; i < 26; i++) {
    sprays.push(dot(i % 3 ? cream : gold, 704 + rand() * 80, 634 + rand() * 18, rand() * 4 + 1));
  }
  await stage("Foreground/Spray", sprays);
  const flight: Args[] = [];
  for (const [x, y, s] of [
    [649, 217, 1.2],
    [746, 157, 0.68],
    [779, 182, 0.86],
    [866, 122, 0.41],
    [1000, 318, 0.48],
    [942, 300, 0.73],
  ]) {
    flight.push(
      taper(
        ink,
        s * 7,
        "M" + [x - s * 48, y - s * 16].join(" ") + " Q" + [x - s * 18, y - s * 17, x, y + 4].join(" "),
        [0, 0.69, 0.96, 0.55],
      ),
      taper(
        ink,
        s * 7,
        "M" + [x, y + 4].join(" ") + " Q" + [x + s * 7, y - s * 22, x + s * 42, y - s * 28].join(" "),
        [0.7, 1, 0.8, 0],
      ),
    );
  }
  for (let i = 0; i < 33; i++) flight.push(dot(cream, rand() * 1440, rand() * 135, 1 + rand() * 2));
  flight.push(
    { ...polygon(cream, 433, 159, 1440, 62, 1440, 174, 431, 174), opacity: 0.13 },
    { ...dot(gold, 429, 169, 95), opacity: 0.18 },
    { ...dot(gold, 429, 169, 58), opacity: 0.4 },
    dot(light, 429, 169, 24),
    taper(light, 4, "M343 169 Q447 166 578 169"),
  );
  await stage("Light/Flight", flight);
  const original = await op("preview", { max_side: 1600 });
  const digest = hash(original.png);
  await op("checkpoint", { file: file + ".kra" });
  await op("export", { file: file + ".png" });
  await op("canvas", { action: "close" });
  const reopened = await client.tool("canvas", { action: "open", file: file + ".kra" });
  const preview = await client.tool("preview", { doc: reopened.doc, max_side: 1600 });
  assert.equal(hash(preview.png), digest, "The saved painting and the preview differ.");
  const replay = exportReplay({ session: state.session, file: file + ".kra", title: "Beacon" });
  assert.equal(replay.frames, layers);
  const report = { file, session: state.session, layers, count, hash: digest };
  writeFileSync(join(root, ".local", "study-report.json"), JSON.stringify(report, null, 2));
  console.log(report, replay.file);
} finally {
  client.close();
}
