# Krita Atelier MCP

English | [简体中文](README.zh-CN.md)

Paint a layered illustration in a running copy of Krita. An MCP client can lay down native strokes, inspect the result as a PNG, refine a small area, and save an editable KRA.

![Beacon, a striped lighthouse on a headland at sunset, painted by the included example](docs/media/beacon.png)

**[Beacon](examples/beacon.ts)** combines 483 drawing commands in 15 recorded passes. Its sky is an editable gradient. The sea, headland, buildings, and light occupy separate layer groups.

## What you can do

- **Edit a whole pass.** Group layer settings, strokes and filter masks in one [transaction](docs/tools.md#transactions) with one preview and one Atelier undo.
- **Paint soft light.** Use a rotated [soft ellipse](docs/tools.md#soft-ellipses) with a multicolor radial ramp and adjustable feather.
- **Measure a mismatch.** [Sample aligned colors](docs/tools.md#reference-measurements), compare luma, saturation and noise, or inspect color and contour maps.
- **Paint with installed presets.** Send pressure curves, filled silhouettes, tapered strokes, and named swatches. Inspect a region, isolate a layer, or mirror a preview.
- **Work in layers.** Make a trial copy, clip shadows, add a transparency mask, and adjust a transform or filter after reopening the KRA.
- **Keep large paintings responsive.** Ordinary strokes use incremental updates. [Automatic Gaussian masks](docs/tools.md#gaussian-masks-on-large-paintings) grow with the painted area and remember their coverage across KRA sessions.
- **Plan a pose.** Compare an aligned reference, place joints and hand contacts, check perspective, and draw construction marks on a separate layer.
- **Review the process.** Record selected batches, undo a batch, and export a self-contained HTML viewer with an optional reference.

Read the [tool guide](docs/tools.md), [figure guide](docs/figures.md), or [agent skill](skills/krita-atelier/SKILL.md).

## Install on Windows

Tested with **Krita 5.3.5** on Windows, including a portable installation, and **Node.js 24** with npm. Use a Krita build with its Python plugin manager and PyQt5.

1. Clone this repository or extract the source ZIP into a writable directory you intend to keep. Start Krita once, then close it.
2. Open PowerShell in the project directory and run the installer.

```powershell
.\setup.cmd
```

For a portable installation outside the usual locations, pass the folder that contains `bin`.

```powershell
.\setup.cmd --krita "<portable Krita folder>"
```

3. Start Krita and run `npm.cmd run doctor`. Look for the running plugin version and the preset count.
4. Configure a client using the table below. Open a new client session and call `studio_state`. A connected empty studio returns `current: null`.

The installer previews its changes, installs the locked Node dependencies, copies the Python plugin, enables its entry in Krita, and prints a client configuration. The server runs directly from the checkout. [Setup and troubleshooting](docs/setup.md) covers manual setup, custom profiles, upgrades, and removal.

## Connect a client

Run the command from the project directory. Each command prints a configuration using the current Node executable and server entry point. Merge the relevant entry into your client's settings.

| Client | Generate settings | Where to use them |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | `node src/config.ts codex` | Add the generated `[mcp_servers.krita_atelier]` table to `config.toml`. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `node src/config.ts` | Use the `krita_atelier` object inside `mcpServers` with `claude mcp add-json`, or merge it into project MCP settings. |
| [Cursor](https://cursor.com/docs/context/mcp) | `node src/config.ts` | Merge the `mcpServers` entry into `mcp.json` for a client using that format. |

The optional [Krita Atelier skill](skills/krita-atelier/SKILL.md) teaches an agent how to plan and critique a painting. For [Codex](https://developers.openai.com/codex/skills/), place the `krita-atelier` folder from the skill ZIP or from `skills` under the project's `.agents/skills` directory. The MCP connection supplies the tools independently of the skill.

## Try the example

With the bridge connected, run these commands in order.

```powershell
npm.cmd run study
npm.cmd run verify:study
```

## Local data and control

By default, document tools see only canvases opened or created through Atelier. Enable access to existing Krita documents with `--allow-existing` during setup. The client receives the metadata and images it requests. The bridge uses a per-session named pipe and provides a fixed set of 17 tools.

Use the **Atelier** actions under **Tools → Scripts** to pause, resume, stop, or undo a batch. A stopped batch can leave completed strokes on the canvas.

The default artwork directory is `artwork`. Installation records, configuration backups, and requested progress frames live under `.local`. Recording full drawing commands is opt-in.

## License

Krita Atelier MCP is an independent project licensed under **GPL-3.0-only**. See [LICENSE](LICENSE) and [third-party notices](NOTICE.md).
