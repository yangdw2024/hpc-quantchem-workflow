import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const BUNDLED_SKILL_RANK = 600
const PROVIDER_NAME = 'hpc-quantchem-workflow'
const SKILL_DIR_URL = new URL('./', import.meta.url)
const SKILL_MD_URL = new URL('SKILL.md', SKILL_DIR_URL)
const RESOURCE_BASE = {
  kind: 'directory',
  path: fileURLToPath(SKILL_DIR_URL),
}

function parseSkillMarkdown(raw) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---\r?\n*/.exec(raw)
  let description = 'Zero-hardcoding AI Agent skill & CLI toolkit for SSH HPC clusters (SGE/Slurm/PBS), Gaussian 16 workflows (Opt+Freq, TD-DFT, S1 opt, reorganization energy, dimer electronic coupling), Marcus charge-transfer kinetics, and Multiwfn_noGUI queued batch analysis.'
  let body = raw
  if (match) {
    body = raw.slice(match[0].length)
    const descMatch = /^description:\s*(?:"([\s\S]*?)"|'([\s\S]*?)'|([^\r\n]+))/m.exec(match[1])
    const extracted = descMatch && (descMatch[1] || descMatch[2] || descMatch[3])
    if (extracted && extracted.trim()) description = extracted.trim()
  }
  return { description, body }
}

const CANDIDATE = {
  name: 'hpc-quantchem-workflow',
  description: 'Zero-hardcoding AI Agent skill & CLI toolkit for SSH HPC clusters (SGE/Slurm/PBS), Gaussian 16 workflows (Opt+Freq, TD-DFT, S1 opt, reorganization energy, dimer electronic coupling), Marcus charge-transfer kinetics, and Multiwfn_noGUI queued batch analysis.',
  invocation: {
    modelInvocable: true,
    userInvocable: true,
  },
  provider: PROVIDER_NAME,
  source: 'bundled',
  resourceBase: RESOURCE_BASE,
  rank: BUNDLED_SKILL_RANK,
  locator: SKILL_MD_URL,
}

const provider = {
  name: PROVIDER_NAME,
  async list() {
    try {
      const raw = await readFile(SKILL_MD_URL, 'utf8')
      const { description } = parseSkillMarkdown(raw)
      return [{ ...CANDIDATE, description }]
    } catch {
      return [CANDIDATE]
    }
  },
  async get() {
    const raw = await readFile(SKILL_MD_URL, 'utf8')
    const { description, body } = parseSkillMarkdown(raw)
    return {
      name: CANDIDATE.name,
      description,
      invocation: CANDIDATE.invocation,
      provider: CANDIDATE.provider,
      source: CANDIDATE.source,
      resourceBase: RESOURCE_BASE,
      content: body,
    }
  },
}

export const name = 'skill-hpc-quantchem-workflow'
export const inject = ['skills']

export function apply(ctx) {
  ctx.skills.registerProvider(() => provider)
}
