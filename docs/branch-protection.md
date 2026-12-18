# Branch Protection & Repository Security Policy

## Core Policy: Nobody Pushes Directly to `main`

`main` is strictly protected. **Zero direct pushes are permitted**, including from:

- Repository owner
- Repository administrators
- Maintainers
- Collaborators
- External contributors

Every single change to `main` must enter through a Pull Request that passes CI (`test`), satisfies Code Owner and peer review requirements, resolves all review conversations, and merges cleanly via **Squash and merge**.

---

## GitHub Repository Ruleset

The declarative ruleset configuration lives at [`.github/rulesets/protect-main.json`](../.github/rulesets/protect-main.json).

### Enforced Rules Summary

| Setting                                    | Value / Rule                                       |
| :----------------------------------------- | :------------------------------------------------- |
| **Target**                                 | `branch` (`~DEFAULT_BRANCH` → `main`)              |
| **Enforcement**                            | `active`                                           |
| **Bypass Actors**                          | `[]` (Empty — no admin, owner, or role bypasses)   |
| **Pull Request Required**                  | Yes (prevents direct pushes/updates to `main`)     |
| **Required Approvals**                     | At least `1`                                       |
| **Dismiss Stale Approvals on Push**        | Enabled (`true`)                                   |
| **Require Code Owner Review**              | Enabled (`true`, backed by `.github/CODEOWNERS`)   |
| **Require Last Push Approval**             | Enabled (`true`)                                   |
| **Require Conversation Resolution**        | Enabled (`true`)                                   |
| **Allowed Merge Methods**                  | `["squash"]` (Squash merging only)                 |
| **Required Status Checks**                 | `test` (aggregate job in `.github/workflows/ci.yml`) |
| **Require Branch Up to Date Before Merge** | Enabled (`strict_required_status_checks_policy: true`) |
| **Require Linear History**                 | Enabled (`required_linear_history`)                |
| **Block Force Pushes**                     | Enabled (`non_fast_forward`)                       |
| **Block Branch Deletion**                  | Enabled (`deletion`)                               |

> [!NOTE]
> Direct updates to `main` are blocked by requiring a Pull Request (`pull_request` rule) with an empty `bypass_actors` list (`[]`). Do **not** add an `update` restriction rule on top of `pull_request`, as the `update` rule blocks all branch updates including Pull Request merges.

---

## Applying the Ruleset via GitHub CLI

Review `.github/rulesets/protect-main.json` carefully before applying. Ensure you are authenticated with GitHub CLI (`gh auth login`) and have repository admin access.

Run the following command (replace `OWNER/REPO` with `25Iqbalhossain/iqbyte-local-coding-agent`):

```bash
gh api -X POST repos/OWNER/REPO/rulesets --input .github/rulesets/protect-main.json
```

For this repository specifically:

```bash
gh api -X POST repos/25Iqbalhossain/iqbyte-local-coding-agent/rulesets --input .github/rulesets/protect-main.json
```

To verify the active ruleset afterward:

```bash
gh api repos/25Iqbalhossain/iqbyte-local-coding-agent/rulesets
```

---

## GitHub Repository Settings Checklist

After merging this configuration into `main` and applying the ruleset, complete the following repository settings in GitHub (**Settings**):

### 1. General → Pull Requests

- [ ] **Allow squash merging**: Enabled (and **disable** merge commits and rebase merging to match the ruleset).
- [ ] **Always suggest updating pull request branches**: Enabled (recommended).
- [ ] **Automatically delete head branches**: Enabled.
- *Eligibility*: Available on all GitHub plans (Free, Pro, Team, Enterprise) for public and private repositories.

### 2. Rules → Rulesets

- [ ] **Protect main**: Active (`protect-main.json` applied via `gh api` or created in UI).
- *Eligibility*: Repository Rulesets are available for **public repositories on all plans** (including GitHub Free). Private repositories require GitHub Pro, Team, or Enterprise.

### 3. Code Security and Analysis

Navigate to **Settings → Code security and analysis**:

- [ ] **Private vulnerability reporting**: Enabled.
  - *Eligibility*: Available for **public repositories** on GitHub Free/Pro/Team/Enterprise.
- [ ] **Dependabot alerts**: Enabled.
  - *Eligibility*: Available on all plans for public and private repositories.
- [ ] **Dependabot security updates**: Enabled.
  - *Eligibility*: Available on all plans for public and private repositories.
- [ ] **Secret scanning**: Enabled.
  - *Eligibility*: Free for **public repositories**; requires GitHub Advanced Security for private repositories.
- [ ] **Push protection** (Secret scanning push protection): Enabled.
  - *Eligibility*: Free for **public repositories**; requires GitHub Advanced Security for private repositories.
- [ ] **CodeQL analysis** (Default or Advanced setup): Enabled for Python and GitHub Actions.
  - *Eligibility*: Free for **public repositories**; requires GitHub Advanced Security for private repositories.
