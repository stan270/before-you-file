# Related tools and maintainer workflows

Before You File checks a reporter's draft before submission. Its [optional plugins](../README.md#optional-plugins) run a trusted local reproduction or ask [Greenlight](https://github.com/CloudCorpRecords/greenlight) about an existing issue. The projects below stay separate. These descriptions summarize the projects' stated purposes. They imply no measured accuracy or endorsement.

## For maintainers

Choose a workflow for your own queue. Review its permissions, data sharing and proposed actions before enabling labels, comments or replies.

| Project | How to use it separately |
|---|---|
| triagekit | Review its deterministic quality and duplicate digest when triaging filed issues. |
| [github/ai-moderator](https://github.com/github/ai-moderator) | Evaluate its Action for tagging possible spam or AI-generated submissions. Keep moderation decisions with maintainers. |
| GitHub's official Actions examples | Adapt a workflow to apply duplicate, completeness or spam labels using your own repository rules. |
| Signal-OSS | Review its heuristic scores and decide whether to enable comments on incoming issues. |
| Issue AI Agent | Evaluate its issue classification and auto-replies against your team's triage process. |

Those tasks concern a maintainer's backlog and can involve repository writes. Bundling them would expand the permissions and scope of a reporter's read-only check.

## Other approaches to evidence

- **repro-check** uses an LLM to review draft text. Reporters can use it separately for wording feedback after deciding what text a model may receive. The default Before You File checks require no model.
- **FixedYet** describes an issue-URL workflow for reproducing pure-Python bugs with pytest in a Docker sandbox. It requires a model key and Docker. The idea of comparing actual runs informed the local plugin. Before You File uses no FixedYet code or service and provides no sandbox.
- **Hitchless** is a closed service. The project review found no public benchmark as of 2026-12-14. Evaluate the service separately with your own examples and data-handling requirements.
