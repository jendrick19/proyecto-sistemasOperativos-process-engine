# Guía de contribución

## Flujo de trabajo
`main` **no tiene protección**: no hace falta pedir aprobación a nadie para subir cambios.
Se puede hacer push directo a `main` o, si prefieres que alguien revise, abrir un PR y
fusionarlo tú mismo.

1. Toma una issue del tablero y asígnatela.
2. Trae lo último antes de empezar: `git switch main` y `git pull`.
3. Commits pequeños con [Conventional Commits](https://www.conventionalcommits.org/es/):
   `feat(scheduling): agregar Round Robin`, `test(ipc): estrés productor-consumidor`.
4. Antes de subir: `ruff check . ; ruff format . ; mypy ; pytest` (todo en verde).
   Nadie bloquea tu push, así que esta revisión depende de ti.
5. Vuelve a hacer `git pull` justo antes de `git push`, para no pisar el trabajo de otros.
   Si hay conflictos, resuélvelos en tu PC y corre las pruebas otra vez.
6. Si cierras una issue, menciónala en el commit (`Closes #12`).

**Reglas para no romper `main`:**
- Nunca uses `git push --force` (ni `-f`) sobre `main`: borra el trabajo de los demás.
- El CI sigue corriendo en cada push. Si se pone en rojo, quien lo rompió lo arregla primero.
- Si un cambio toca archivos de otra escuadra, avisa en el chat antes de subirlo.

## Reglas de código
- Tipado completo (`mypy --strict`). Nada de `Any` sin justificación.
- Docstrings en español con vocabulario de SO (PCB, ráfaga, quantum, context switch...).
- Sin `print` en la librería: usa `logging`. Solo la CLI imprime (con `rich`).
- Errores con excepciones propias y mensajes claros; nunca `except:` vacío.
- Recursos (pipes, memoria compartida, procesos) siempre con `with` o `try/finally`.
- Cada función pública nueva viene con su test.
- Tiempos en *ticks* enteros; la simulación debe ser determinista (semilla fija).

## Interfaces entre escuadras
Las definen los 5 líderes en la reunión del día 2 (PCB, estados, eventos, `Scheduler`,
métricas). Una vez acordadas, se listan aquí y quedan congeladas:
agregar algo = avisar en el chat de líderes; renombrar o quitar = acuerdo de los 5 líderes.

| Archivo | Escuadra dueña | Estado |
|---|---|---|
| _por definir_ | | |
