# Global Rule — `obsidian-vault-factory`

When `OVF_VAULT_PATH` is set in the environment and you work inside any repository on this machine:

1. **Validated direct writes:** Create or update notes inside `$OVF_VAULT_PATH` using the `obsidian-vault-factory` CLI and skills (`vault-notes`, `vault-fix`, `vault-links`, `vault-summary`). After editing YAML frontmatter manually, run `obsidian-vault-factory sync <note>`.
2. **Automatic daily logging:** After completing a meaningful technical milestone, infrastructure change, or architectural pivot in any repository, append an idempotent entry directly to the configured vault's daily note:
   ```bash
   obsidian-vault-factory daily \
     --date YYYY-MM-DD \
     --project "[[project-name]]" \
     --log "**[scope]** concise summary of the delivered change" \
     --decision "**[scope]** *Initial idea:* ... -> *Analysis:* ... -> *Result:* ..."
   ```
   - Mention the daily log update in **one short line** at the end of your reply.
   - Skip trivial questions or exploratory edits without durable technical outcomes.
3. **No automatic commits:** Leave vault changes in the working tree for user review and commit.
4. **Zero secrets:** Never write `.env` contents, API keys, passwords, tokens, cookies, or private keys into the vault.
5. **Respect user presets:** Honor `<vault>/.vault-factory/schema.json` (Schema v2.0) when present; do not overwrite existing `permalink:` or `aliases:` fields.
