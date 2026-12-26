# Installation and maintenance

## Manual installation

Use a writable checkout, a Windows build of Krita with the Python plugin manager and PyQt5, and Node.js with npm. The [package manifest](../package.json) lists the minimum Node.js version under `engines.node`. Start Krita once to initialize the profile, then close all Krita instances. PowerShell commands below run from the checkout.

```powershell
node src/install.ts install --dry-run
npm.cmd ci --ignore-scripts
npm.cmd run setup
```

Open Krita and run `npm.cmd run doctor`. The last checks use the running plugin. The doctor reports the installed version, document policy, recording mode, and connection status.

`setup.cmd` combines the three steps and prints a Codex configuration. `.\setup.cmd --dry-run` prints the plan without installing dependencies or writing the plugin.

## Verify the connection

Compare `studio_state.atelier` with `version` in the [package manifest](../package.json). The client's [tool list](tools.md#tool-index) should include `transaction`, `soft_ellipse` inside the `paint` and `fill` stroke schemas, and `analyze` among the `reference` actions.

## Settings

| Option | Purpose |
| --- | --- |
| `--krita` | Path to the executable, the portable folder, or its `bin` directory. Discovery also checks `KRITA_EXE`, saved settings, standard install locations, and PATH. |
| `--resources` | Krita's active resource directory containing `pykrita`. Defaults to the Krita folder in roaming application data. |
| `--config` | Active `kritarc` configuration file. Defaults to the one in local application data. |
| `--output` | Root for artwork and its `references` subdirectory. Defaults to `artwork` inside the checkout. |
| `--managed-only` | Default for new installations. Restrict document commands to canvases created or opened by Atelier during the current session. |
| `--allow-existing` | Include manually opened documents in studio state and allow work on the active document. |
| `--journal frames` | Default. Persist explicitly requested progress images and the associated checkpoint information. |
| `--journal full` | Also log changed operations and their arguments for local debugging. |
| `--dry-run` | Print the resolved settings and planned file changes. |

`KRITA_RESOURCE_DIR`, `KRITA_CONFIG` and `KRITA_OUTPUT_DIR` are environment equivalents of the directory and configuration flags. Explicit options take priority over the environment, then saved settings, then defaults.

For a custom profile, locate its resource directory through Krita's resource manager and pass that location and its matching configuration to setup. These options select installation destinations. Krita itself controls which configuration and Python search paths it loads. A one-time resource override can discover the desktop entry without making the Python module importable. Use the profile's persistent resource settings.

## Updating and removing

With Krita closed, update the files in the same checkout and run `.\setup.cmd` again. The installer records checksums for the plugin files it owns, preserves the previous enable flag, and backs up nonempty configuration files before changes. It rejects files with unexpected local edits and plugins owned by a different checkout.

Restart Krita to load the updated Python plugin. Reconnect the MCP server in your client to reload its tool descriptions and input schemas. If you installed the optional skill separately, update that copy from the matching skill ZIP. [Verify both ends of the connection](#verify-the-connection).

To switch profiles or move the checkout, remove the plugin from the old location first.

```powershell
npm.cmd run remove:plugin -- --dry-run
npm.cmd run remove:plugin
```

Removal restores the original plugin setting when the installed flag is unchanged. It preserves unrelated plugin files, artwork, configuration backups, and local history. Remove the corresponding client entry separately. A new Node installation or a moved checkout calls for regenerating client settings.

## Connection checks

| Symptom | Check |
| --- | --- |
| Krita executable missing | Run `.\setup.cmd --krita "<portable Krita folder>" --dry-run`. |
| Python plugin missing | Open **Settings → Configure Krita → Python Plugin Manager**. Look for **Krita Atelier MCP**, check its import message and restart Krita after enabling. |
| Bridge offline | Check `npm.cmd run doctor` in the checkout that installed the plugin. Start Krita with the matching profile. An import failure may produce `.local/run/startup-error.log`. |
| The plugin version matches but the client omits `transaction` | Compare the client's server path with `node src/config.ts` or `node src/config.ts codex`. Reconnect the server or restart the client to reload the tool list. |
| The client lists `transaction` but Krita reports an older version | Close Krita, rerun `.\setup.cmd` from the intended checkout, restart Krita and run `npm.cmd run doctor`. |
| No current document | Create a new canvas with `canvas` or select a managed document. For manually opened work use the existing-document option. |
| No preset found | Search `brushes` by a short substring. The included example needs the default `b) Basic-1` preset. |
| Long batch timed out | Read the operation receipt and the active preview before retrying. The generated Codex configuration sets a 135-second tool timeout. |
| Unmanaged plugin detected | Keep the existing installation or remove it through its original installation method before switching. |

The server writes MCP messages to standard output. The installer, doctor, and configuration generator run separately from the server.
