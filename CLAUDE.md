# CLAUDE.md

Las instrucciones del proyecto están en [AGENTS.md](AGENTS.md) y valen igual para Claude Code:

@AGENTS.md

## Commits directos, sin pull requests

Solo hay dos desarrolladores en este proyecto, así que no se usan pull requests. Los cambios se suben como commits directos a `main`: haz commits pequeños con mensaje en español y súbelos con `git push origin main` (si `main` avanzó, primero `git pull --rebase origin main`). No abras PR salvo que el usuario lo pida explícitamente.

## Regla del diagrama

`docs/flujo.md` tiene el diagrama Mermaid de todo el flujo. Cualquier cambio que altere el flujo (skills de `.claude/skills/`, `subir_imagen.py`, `docs/`, `.env.example`) debe actualizar ese diagrama y su línea "Última revisión" en el mismo commit o PR.
