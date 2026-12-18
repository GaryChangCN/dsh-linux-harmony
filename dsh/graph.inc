	// Only the immutable installation is shared. Compose profile layers normally.
	if (process.argv[2] === "web" && skippedBundles.size === 0 && !process.env.NODE_PATH &&
		process.env.HOME && !existsSync(join(process.env.HOME, ".node_modules")) &&
		!existsSync(join(process.env.HOME, ".node_libraries"))) {
		const { anchor, rows } = JSON.parse(readFileSync(new URL("./install-graph.json", import.meta.url), "utf8"));
		if (anchor === installAnchor) {
			const packageDirs = new Map(), declarers = new Map(), versions = new Map();
			for (const [name, dir, from, version] of rows) {
				packageDirs.set(name, dir);
				declarers.set(name, from);
				versions.set(name, version ?? undefined);
			}
			return { packageNames: new Set(packageDirs.keys()), packageDirs, declarers, versions };
		}
	}
