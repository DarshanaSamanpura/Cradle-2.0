# Cradle 2.0

**Build governed, AI-native business applications with AI coding agents — and run
people and AI agents as one organisation.**

Cradle 2.0 is a project template. You describe the application you want in a
business requirements document (`AGENT.md`); Claude Code builds it inside an
explicit architecture: a gate for every action, event-driven work between seats,
and memory that learns (the HippoDb fabric).

[Get started](readme.md){ .md-button .md-button--primary }
[View on GitHub](https://github.com/DarshanaSamanpura/Cradle-2.0){ .md-button }
[One-page overview](docs/cradle-overview.html){ .md-button }

## What you get

- **A BRD-first workflow.** `AGENT.md` is the source of truth; code is derived from
  it, and every change updates both in one commit.
- **One gate for every action.** People and AI agents reach the system through the
  same service layer, with declared capabilities and risk classes —
  see [Authorization](docs/reference/AUTHORIZATION.md).
- **Virtual employees.** AI agents hold seats on the organisation chart, with
  delegation, limits and an exception inbox —
  see [Virtual employees](docs/reference/VIRTUAL-EMPLOYEES.md).
- **Event-driven work** between seats — see [Event-driven work](docs/reference/EVENT-DRIVEN-WORK.md).
- **Memory that learns.** Every agent's brain is a HippoDb fabric —
  see the [HippoDb primer](docs/reference/HIPPODB.md).
- **A web UI out of the box**, tests at 80% coverage, and static analysis on every change.

## What you need

Git, Node.js 20, Docker and [Claude Code](https://claude.com/claude-code) — the
[quickstart](readme.md#quickstart) has the steps. For your agents to think and remember
you also need a model provider key (for example Anthropic) and a **HippoDb API key**:
email [dev@behaviol.com](mailto:dev@behaviol.com) to get one.

## The book

*Architecting AI-Native Business Applications with Cradle 2* explains the
architecture end to end. [Read about the book](book.md).

## License

Cradle 2.0 is open source under the
[Apache License 2.0](https://github.com/DarshanaSamanpura/Cradle-2.0/blob/main/LICENSE).
