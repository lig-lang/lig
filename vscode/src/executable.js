const fs = require('node:fs');
const path = require('node:path');

// VS Code's ProcessExecution must receive an absolute executable path.
// In particular, on Windows a bare "lig" can become <cwd>\lig rather than PATH\lig.exe.
function resolveExecutable(configured, cwd, {
  platform = process.platform,
  env = process.env,
  isExecutable = candidate => {
    try {
      if (!fs.statSync(candidate).isFile()) return false;
      fs.accessSync(candidate, platform === 'win32' ? fs.constants.F_OK : fs.constants.X_OK);
      return true;
    } catch { return false; }
  }
} = {}) {
  const windows = platform === 'win32';
  const paths = windows ? path.win32 : path.posix;
  const lookupEnv = name => windows
    ? Object.entries(env).find(([key]) => key.toLowerCase() === name.toLowerCase())?.[1]
    : env[name];
  const name = configured.trim();
  if (!name) return undefined;
  const hasPath = paths.isAbsolute(name) || name.includes('/') || (windows && (name.includes('\\') || /^[A-Za-z]:/.test(name)));
  const candidates = base => {
    // The LIG Windows installer distributes lig.exe; never launch .cmd or .bat via a shell.
    if (!windows) return [base];
    if (paths.extname(base)) return /\.(?:exe|com)$/i.test(base) ? [base] : [];
    return [base + '.exe', base + '.com'];
  };

  if (hasPath) {
    return candidates(paths.resolve(cwd, name)).find(isExecutable);
  }
  for (let directory of (lookupEnv('PATH') || '').split(paths.delimiter)) {
    if (windows) {
      directory = directory.trim();
      if (directory.startsWith('"') && directory.endsWith('"')) directory = directory.slice(1, -1);
    }
    // Do not silently run a similarly named executable from the project directory.
    if (!directory || !paths.isAbsolute(directory)) continue;
    const result = candidates(paths.join(directory, name)).find(isExecutable);
    if (result) return result;
  }

  // VS Code may still have an old PATH if LIG was installed while it was open.
  // Check the official installer location only for the default LIG command.
  if (windows && /^(?:lig|lig\.exe)$/i.test(name)) {
    const localAppData = lookupEnv('LOCALAPPDATA');
    if (localAppData && paths.isAbsolute(localAppData)) {
      const installed = paths.join(localAppData, 'Programs', 'LIG', 'lig.exe');
      if (isExecutable(installed)) return installed;
    }
  }
  return undefined;
}

module.exports = { resolveExecutable };
