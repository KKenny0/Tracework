#!/usr/bin/env node
import fs from 'node:fs';
import { skillCopies, officialSkills, validateSkillSources } from './skill-copies.mjs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import yaml from 'js-yaml';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const cliRoot = path.resolve(scriptDir, '..');
const repoRoot = path.resolve(cliRoot, '..');
const sourceSkillsDir = path.join(repoRoot, 'skills');
const bundledSkillsDir = path.join(cliRoot, 'skills');
const sourceAssetsDir = path.join(repoRoot, 'assets');
const sourceHooksDir = path.join(repoRoot, 'hooks');
const bundledAssetsDir = path.join(cliRoot, 'assets');
const sitePublicDir = path.join(repoRoot, 'site', 'public');
const codexPluginBundleDir = path.join(repoRoot, 'plugins', 'tracework');
const codexPluginSkillsDir = path.join(codexPluginBundleDir, 'skills');
const codexPluginAssetsDir = path.join(codexPluginBundleDir, 'assets');
const codexPluginHooksDir = path.join(codexPluginBundleDir, 'hooks');
const codexPluginManifest = path.join(codexPluginBundleDir, '.codex-plugin', 'plugin.json');
const claudePluginManifest = path.join(codexPluginBundleDir, '.claude-plugin', 'plugin.json');
const sourceCodexPluginManifest = path.join(repoRoot, '.codex-plugin', 'plugin.json');
const sourceClaudePluginManifest = path.join(repoRoot, '.claude-plugin', 'plugin.json');
const claudeMarketplace = path.join(repoRoot, '.claude-plugin', 'marketplace.json');
const codexMarketplace = path.join(repoRoot, '.agents', 'plugins', 'marketplace.json');
const pluginPathsSource = path.join(repoRoot, 'cli', 'src', 'plugin-paths.ts');


const officialAssets = [
  'logo.png',
  'mark.svg',
  'tracework-three-actions.png',
];

const siteBrandAssets = [
  'logo.png',
  'mark.svg',
];

validateSkillSources(repoRoot);

const errors = [];
const maxSkillLines = 500;

function assert(condition, message) {
  if (!condition) errors.push(message);
}

function exists(filePath) {
  return fs.existsSync(filePath);
}

function readJson(filePath) {
  return JSON.parse(fs.readFileSync(filePath, 'utf-8'));
}

function isSemver(version) {
  return typeof version === 'string' && /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/.test(version);
}

function normalizeRel(filePath) {
  return filePath.split(path.sep).join('/');
}

function shouldSkipSkillCopyEntry(name) {
  return name === 'evals' || name.endsWith('-workspace') || name === '__pycache__';
}

function walk(dir, predicate, matches = []) {
  if (!fs.existsSync(dir)) return matches;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const fullPath = path.join(dir, entry.name);
    if (predicate(fullPath, entry)) matches.push(fullPath);
    if (entry.isDirectory()) walk(fullPath, predicate, matches);
  }
  return matches;
}

function parseSkillFrontmatter(skillPath) {
  const skillFile = path.join(skillPath, 'SKILL.md');
  const raw = fs.readFileSync(skillFile, 'utf-8');
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/);
  assert(Boolean(match), `${skillFile} is missing YAML frontmatter`);
  if (!match) return null;
  return yaml.load(match[1]);
}

function readOpenAiMetadata(skillPath, skill) {
  const metadataPath = path.join(skillPath, 'agents', 'openai.yaml');
  if (!exists(metadataPath)) return null;
  try {
    return yaml.load(fs.readFileSync(metadataPath, 'utf-8'));
  } catch (error) {
    assert(false, `${skill}/agents/openai.yaml is invalid YAML: ${error.message}`);
    return null;
  }
}

function validateSkillDirectory(baseDir, skill) {
  const skillPath = path.join(baseDir, skill);
  assert(exists(skillPath), `${skillPath} is missing`);
  assert(exists(path.join(skillPath, 'SKILL.md')), `${skill}/SKILL.md is missing`);
  assert(exists(path.join(skillPath, 'agents', 'openai.yaml')), `${skill}/agents/openai.yaml is missing`);
  if (!exists(path.join(skillPath, 'SKILL.md'))) return;

  const skillFile = path.join(skillPath, 'SKILL.md');
  const skillContent = fs.readFileSync(skillFile, 'utf-8');
  const lineCount = skillContent.split(/\r?\n/).length;
  assert(lineCount <= maxSkillLines, `${skill}/SKILL.md has ${lineCount} lines; keep it under ${maxSkillLines} lines and move details to references/`);
  assert(!/\b(?:python|bash|node)\s+scripts\//.test(skillContent), `${skill}/SKILL.md must call bundled scripts with <this-skill>/scripts/...`);
  assert(!/`scripts\//.test(skillContent), `${skill}/SKILL.md must reference bundled scripts as <this-skill>/scripts/...`);

  if (baseDir === sourceSkillsDir) {
    const refsDir = path.join(skillPath, 'references');
    const scriptsDir = path.join(skillPath, 'scripts');
    const existingRefs = new Set(
      exists(refsDir) ? fs.readdirSync(refsDir).filter(name => fs.statSync(path.join(refsDir, name)).isFile()) : [],
    );
    const existingScripts = new Set(
      exists(scriptsDir) ? fs.readdirSync(scriptsDir).filter(name => fs.statSync(path.join(scriptsDir, name)).isFile()) : [],
    );
    const skillDocs = [skillFile];
    for (const refName of existingRefs) {
      if (refName.endsWith('.md')) skillDocs.push(path.join(refsDir, refName));
    }
    const allTexts = skillDocs.map(docPath => fs.readFileSync(docPath, 'utf-8')).join('\n');
    for (const docPath of skillDocs) {
      const docRel = normalizeRel(path.relative(repoRoot, docPath));
      const docContent = fs.readFileSync(docPath, 'utf-8');
      const escapes = docContent.match(/(?:\]\(|`)\.\.\/[^\s`)]+/g) || [];
      assert(escapes.length === 0, `${docRel} must be self-contained without ../ escapes: ${escapes.join(', ')}`);
      for (const match of docContent.matchAll(/references\/([a-z0-9][a-z0-9-]+\.(?:md|yaml))/g)) {
        assert(existingRefs.has(match[1]), `${docRel} references missing file references/${match[1]}`);
      }
      for (const match of docContent.matchAll(/<this-skill>\/scripts\/([a-z0-9_.-]+)/g)) {
        assert(existingScripts.has(match[1]), `${docRel} references missing script scripts/${match[1]}`);
      }
      assert(!docContent.includes('report_items'), `${docRel} must not reference removed legacy report_items parser`);
      assert(!/write\s+(?:new\s+)?entries\s+with\s+`?source:\s*["']?arch-doc/i.test(docContent)
        || docContent.includes('Do not write new entries with `source: "arch-doc"`'),
        `${docRel} must not instruct writing new arch-doc entries`);
    }
    for (const refName of existingRefs) {
      assert(allTexts.includes(refName), `${skill}/references/${refName} is an orphan reference not linked by SKILL.md or another reference`);
    }
  }

  const frontmatter = parseSkillFrontmatter(skillPath);
  if (frontmatter) {
    assert(frontmatter.name === skill, `${skill} frontmatter name must be ${skill}`);
    assert(typeof frontmatter.description === 'string' && frontmatter.description.trim().length > 0, `${skill} description is required`);
    const keys = Object.keys(frontmatter);
    const allowed = new Set(['name', 'description']);
    for (const key of keys) {
      assert(allowed.has(key), `${skill} frontmatter has unsupported key: ${key}`);
    }
  }

  const metadata = readOpenAiMetadata(skillPath, skill);
  const iface = metadata?.interface;
  assert(iface && typeof iface === 'object', `${skill}/agents/openai.yaml must define interface metadata`);
  if (iface) {
    for (const field of ['display_name', 'short_description', 'default_prompt']) {
      assert(typeof iface[field] === 'string' && iface[field].trim().length > 0, `${skill}/agents/openai.yaml interface.${field} is required`);
    }
    assert(String(iface.default_prompt || '').includes(`$${skill}`), `${skill}/agents/openai.yaml default_prompt must mention $${skill}`);
    if (skill === 'daily') {
      const dailyMetadata = `${iface.short_description || ''}\n${iface.default_prompt || ''}`.toLowerCase();
      assert(dailyMetadata.includes('raw entries') || dailyMetadata.includes('raw entry'), 'daily agents/openai.yaml must present daily as raw-entry-first');
      assert(!dailyMetadata.includes('git activity'), 'daily agents/openai.yaml must not present git activity as the primary source');
    }
  }
}

function collectRelativeFiles(root) {
  const files = [];
  function visit(dir, prefix = '') {
    if (!fs.existsSync(dir)) return;
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (entry.isDirectory() && shouldSkipSkillCopyEntry(entry.name)) continue;
      const fullPath = path.join(dir, entry.name);
      const relativePath = prefix ? `${prefix}/${entry.name}` : entry.name;
      if (entry.isDirectory()) {
        visit(fullPath, relativePath);
      } else {
        files.push(relativePath);
      }
    }
  }
  visit(root);
  return files.sort();
}

function assertSkillTreeCopyMatches(sourceRoot, copyRoot, label) {
  for (const skill of officialSkills) {
    const sourcePath = path.join(sourceRoot, skill);
    const copyPath = path.join(copyRoot, skill);
    const sourceFiles = collectRelativeFiles(sourcePath);
    const copyFiles = collectRelativeFiles(copyPath);
    assert(
      JSON.stringify(copyFiles) === JSON.stringify(sourceFiles),
      `${label}/${skill} file list is stale or incomplete`,
    );
    for (const relativeFile of sourceFiles) {
      const sourceFile = path.join(sourcePath, relativeFile);
      const copyFile = path.join(copyPath, relativeFile);
      if (!exists(copyFile)) continue;
      const sourceContent = fs.readFileSync(sourceFile);
      const copyContent = fs.readFileSync(copyFile);
      assert(sourceContent.equals(copyContent), `${label}/${skill}/${relativeFile} is stale`);
    }
  }
}

function assertAssetCopyMatches(sourceRoot, copyRoot, label) {
  const expected = [...officialAssets].sort();
  const actual = fs.existsSync(copyRoot)
    ? fs.readdirSync(copyRoot).filter(name => fs.statSync(path.join(copyRoot, name)).isFile()).sort()
    : [];
  assert(JSON.stringify(actual) === JSON.stringify(expected), `${label} assets must contain only official assets: ${expected.join(', ')}`);
  for (const asset of officialAssets) {
    const sourceFile = path.join(sourceRoot, asset);
    const copyFile = path.join(copyRoot, asset);
    assert(exists(sourceFile), `Official source asset is missing: assets/${asset}`);
    assert(exists(copyFile), `${label} asset is missing: ${asset}`);
    if (exists(sourceFile) && exists(copyFile)) {
      assert(fs.readFileSync(sourceFile).equals(fs.readFileSync(copyFile)), `${label} asset is stale: ${asset}`);
    }
  }
}

function assertSelectedAssetCopies(sourceRoot, copyRoot, assets, label) {
  for (const asset of assets) {
    const sourceFile = path.join(sourceRoot, asset);
    const copyFile = path.join(copyRoot, asset);
    assert(exists(sourceFile), `Source asset is missing: assets/${asset}`);
    assert(exists(copyFile), `${label} asset is missing: ${asset}`);
    if (exists(sourceFile) && exists(copyFile)) {
      assert(fs.readFileSync(sourceFile).equals(fs.readFileSync(copyFile)), `${label} asset is stale: ${asset}`);
    }
  }
}

function assertNoForbiddenSkillArtifacts(root, label) {
  // Local private evals/workspaces/__pycache__ are gitignored and skipped by
  // copy-skills. Packaging safety is enforced on cli/skills and
  // plugins/tracework, which must not contain those directories.
  // Source-tree check only fails on stray ship-risk files that are not the
  // intentional local-only skip set.
  const forbidden = walk(root, (fullPath, entry) => {
    if (entry.isDirectory()) return false;
    if (shouldSkipSkillCopyEntry(entry.name)) return false;
    return entry.name.endsWith('.pyc') || entry.name === '.DS_Store';
  });
  for (const item of forbidden) {
    errors.push(`Forbidden skill artifact in ${label}: ${normalizeRel(path.relative(repoRoot, item))}`);
  }
}

assert(exists(bundledSkillsDir), 'cli/skills is missing. Run npm run copy-skills first.');
assert(exists(codexPluginBundleDir), 'plugins/tracework is missing. Run npm run copy-skills first.');
assert(exists(codexPluginManifest), 'plugins/tracework/.codex-plugin/plugin.json is missing. Run npm run copy-skills first.');
assert(exists(claudePluginManifest), 'plugins/tracework/.claude-plugin/plugin.json is missing. Run npm run copy-skills first.');
assert(exists(sourceCodexPluginManifest), '.codex-plugin/plugin.json is missing');
assert(exists(sourceClaudePluginManifest), '.claude-plugin/plugin.json is missing');

const allowedPluginBundleEntries = new Set(['.codex-plugin', '.claude-plugin', 'skills', 'assets', 'hooks']);
if (exists(codexPluginBundleDir)) {
  for (const entry of fs.readdirSync(codexPluginBundleDir)) {
    assert(allowedPluginBundleEntries.has(entry), `Unexpected plugin bundle entry: plugins/tracework/${entry}`);
  }
}

for (const skill of officialSkills) {
  validateSkillDirectory(sourceSkillsDir, skill);
  validateSkillDirectory(bundledSkillsDir, skill);
  validateSkillDirectory(codexPluginSkillsDir, skill);
}

const bundledNames = fs.existsSync(bundledSkillsDir)
  ? fs.readdirSync(bundledSkillsDir).filter(name => fs.statSync(path.join(bundledSkillsDir, name)).isDirectory())
  : [];
for (const name of bundledNames) {
  assert(officialSkills.includes(name), `Unexpected bundled skill directory: ${name}`);
}

const codexPluginNames = fs.existsSync(codexPluginSkillsDir)
  ? fs.readdirSync(codexPluginSkillsDir).filter(name => fs.statSync(path.join(codexPluginSkillsDir, name)).isDirectory())
  : [];
for (const name of codexPluginNames) {
  assert(officialSkills.includes(name), `Unexpected Codex plugin skill directory: ${name}`);
}

assertNoForbiddenSkillArtifacts(sourceSkillsDir, 'skills');

const forbiddenBundled = walk(bundledSkillsDir, (fullPath, entry) => (
  entry.isDirectory() && shouldSkipSkillCopyEntry(entry.name)
));
for (const dir of forbiddenBundled) {
  errors.push(`Forbidden bundled directory: ${path.relative(cliRoot, dir)}`);
}

const forbiddenCodexPlugin = walk(codexPluginSkillsDir, (fullPath, entry) => (
  entry.isDirectory() && shouldSkipSkillCopyEntry(entry.name)
));
for (const dir of forbiddenCodexPlugin) {
  errors.push(`Forbidden Codex plugin directory: ${path.relative(repoRoot, dir)}`);
}

assertSkillTreeCopyMatches(sourceSkillsDir, bundledSkillsDir, 'cli/skills');
assertSkillTreeCopyMatches(sourceSkillsDir, codexPluginSkillsDir, 'plugins/tracework/skills');
assert(exists(sourceHooksDir), 'hooks is missing');
assert(exists(path.join(sourceHooksDir, 'hooks.json')), 'hooks/hooks.json is missing');
assert(exists(codexPluginHooksDir), 'plugins/tracework/hooks is missing. Run npm run copy-skills first.');
if (exists(path.join(sourceHooksDir, 'hooks.json'))) {
  const hookConfig = readJson(path.join(sourceHooksDir, 'hooks.json'));
  const stopHandlers = hookConfig?.hooks?.Stop;
  assert(Array.isArray(stopHandlers) && stopHandlers.length === 1, 'hooks/hooks.json must define one Stop matcher group');
  const command = stopHandlers?.[0]?.hooks?.[0]?.command;
  assert(
    typeof command === 'string'
      && command.includes('${CLAUDE_PLUGIN_ROOT}/skills/capture/scripts/tracework_sessions.py')
      && command.endsWith(' observe'),
    'Tracework Stop hook must call the bundled metadata-only session observer',
  );
}
if (exists(sourceHooksDir) && exists(codexPluginHooksDir)) {
  const sourceHookFiles = collectRelativeFiles(sourceHooksDir);
  const bundledHookFiles = collectRelativeFiles(codexPluginHooksDir);
  assert(
    JSON.stringify(sourceHookFiles) === JSON.stringify(bundledHookFiles),
    'plugins/tracework/hooks file list is stale or incomplete',
  );
  for (const relativeFile of sourceHookFiles) {
    const sourceFile = path.join(sourceHooksDir, relativeFile);
    const bundledFile = path.join(codexPluginHooksDir, relativeFile);
    if (exists(bundledFile)) {
      assert(
        fs.readFileSync(sourceFile).equals(fs.readFileSync(bundledFile)),
        `plugins/tracework/hooks/${relativeFile} is stale`,
      );
    }
  }
}
assertAssetCopyMatches(sourceAssetsDir, bundledAssetsDir, 'cli/assets');
assertAssetCopyMatches(sourceAssetsDir, codexPluginAssetsDir, 'plugins/tracework/assets');
assertSelectedAssetCopies(sourceAssetsDir, sitePublicDir, siteBrandAssets, 'site/public');

if (exists(sourceCodexPluginManifest) && exists(codexPluginManifest)) {
  const sourceManifest = fs.readFileSync(sourceCodexPluginManifest, 'utf-8');
  const bundleManifest = fs.readFileSync(codexPluginManifest, 'utf-8');
  assert(bundleManifest === sourceManifest, 'Codex plugin manifest copy is stale: plugins/tracework/.codex-plugin/plugin.json');
}

if (exists(sourceClaudePluginManifest) && exists(claudePluginManifest)) {
  const sourceManifest = fs.readFileSync(sourceClaudePluginManifest, 'utf-8');
  const bundleManifest = fs.readFileSync(claudePluginManifest, 'utf-8');
  assert(bundleManifest === sourceManifest, 'Claude plugin manifest copy is stale: plugins/tracework/.claude-plugin/plugin.json');
}

if (exists(sourceCodexPluginManifest)) {
  const manifest = readJson(sourceCodexPluginManifest);
  assert(!('$schema' in manifest), '.codex-plugin/plugin.json must not include $schema; Codex plugin validation rejects it');
  assert(manifest.name === 'tracework', '.codex-plugin/plugin.json name must be tracework');
  assert(isSemver(manifest.version), '.codex-plugin/plugin.json version must be valid semver');
  assert(manifest.skills === './skills/', '.codex-plugin/plugin.json skills must point to ./skills/');
}

if (exists(codexMarketplace)) {
  const marketplace = readJson(codexMarketplace);
  assert(marketplace.name === 'tracework', '.agents/plugins/marketplace.json name must be tracework');
  assert(Array.isArray(marketplace.plugins) && marketplace.plugins.length === 1, '.agents/plugins/marketplace.json must expose exactly one plugin');
  const plugin = marketplace.plugins?.[0];
  assert(plugin?.name === 'tracework', '.agents/plugins/marketplace.json plugin name must be tracework');
  assert(plugin?.source?.source === 'local', '.agents/plugins/marketplace.json plugin source must be local');
  assert(plugin?.source?.path === './plugins/tracework', '.agents/plugins/marketplace.json plugin source path must be ./plugins/tracework');
  assert(!('interface' in plugin), '.agents/plugins/marketplace.json plugin entry should not carry non-standard interface metadata');
}

if (exists(sourceClaudePluginManifest)) {
  const manifest = readJson(sourceClaudePluginManifest);
  assert(manifest.name === 'tracework', '.claude-plugin/plugin.json name must be tracework');
  assert(isSemver(manifest.version), '.claude-plugin/plugin.json version must be valid semver');
}

if (exists(claudeMarketplace)) {
  const marketplace = readJson(claudeMarketplace);
  assert(marketplace.name === 'tracework', '.claude-plugin/marketplace.json name must be tracework');
  assert(Array.isArray(marketplace.plugins) && marketplace.plugins.length === 1, '.claude-plugin/marketplace.json must expose exactly one plugin');
  const plugin = marketplace.plugins?.[0];
  assert(plugin?.name === 'tracework', '.claude-plugin/marketplace.json plugin name must be tracework');
  assert(isSemver(plugin?.version), '.claude-plugin/marketplace.json plugin version must be valid semver');
  assert(plugin?.source === './plugins/tracework', '.claude-plugin/marketplace.json plugin source must be ./plugins/tracework');
}

if (exists(sourceCodexPluginManifest) && exists(sourceClaudePluginManifest) && exists(claudeMarketplace)) {
  const codexVersion = readJson(sourceCodexPluginManifest).version;
  const claudeVersion = readJson(sourceClaudePluginManifest).version;
  const claudeMarketplaceVersion = readJson(claudeMarketplace).plugins?.[0]?.version;
  const pluginPathsContent = exists(pluginPathsSource) ? fs.readFileSync(pluginPathsSource, 'utf-8') : '';
  const pluginPathsVersion = pluginPathsContent.match(/PLUGIN_VERSION\s*=\s*'([^']+)'/)?.[1];
  assert(
    codexVersion === claudeVersion && claudeVersion === claudeMarketplaceVersion,
    `Plugin versions must match across Codex, Claude, and Claude marketplace manifests: ${codexVersion}, ${claudeVersion}, ${claudeMarketplaceVersion}`,
  );
  assert(pluginPathsVersion === codexVersion, `cli/src/plugin-paths.ts PLUGIN_VERSION must match plugin manifests: ${pluginPathsVersion}, ${codexVersion}`);
}

for (const [source, target] of skillCopies) {
  const sourcePath = path.join(repoRoot, source);
  const targetPath = path.join(repoRoot, target);
  assert(exists(sourcePath), `Canonical source is missing: ${source}`);
  assert(exists(targetPath), `Skill-local copy is missing: ${target}`);
  if (exists(sourcePath) && exists(targetPath)) {
    assert(fs.readFileSync(sourcePath).equals(fs.readFileSync(targetPath)), `Skill-local copy is stale: ${target}`);
  }
}

const claudeMdPath = path.join(repoRoot, 'CLAUDE.md');
if (exists(claudeMdPath)) {
  const claudeMd = fs.readFileSync(claudeMdPath, 'utf-8');
  assert(Buffer.byteLength(claudeMd, 'utf-8') <= 300, `CLAUDE.md must stay a minimal pointer (<= 300 bytes), got ${Buffer.byteLength(claudeMd, 'utf-8')}`);
  assert(claudeMd.includes('AGENTS.md'), 'CLAUDE.md must reference AGENTS.md');
}

const agentsMdPath = path.join(repoRoot, 'AGENTS.md');
if (exists(agentsMdPath)) {
  const agentsBytes = Buffer.byteLength(fs.readFileSync(agentsMdPath, 'utf-8'), 'utf-8');
  assert(agentsBytes <= 600, `AGENTS.md must stay minimal (<= 600 bytes), got ${agentsBytes}`);
}

const benchmarksDir = path.join(repoRoot, 'benchmarks');
if (exists(benchmarksDir)) {
  for (const entry of fs.readdirSync(benchmarksDir)) {
    assert(!/TODO.*\.md$/i.test(entry), `benchmarks/${entry} must not track TODO checklists in git`);
  }
}

if (errors.length > 0) {
  console.error('Skill checks failed:');
  for (const error of errors) console.error(`- ${error}`);
  process.exit(1);
}

console.log(`Skill checks passed for ${officialSkills.length} skills.`);
