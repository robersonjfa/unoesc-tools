# 0001 — Effect-like em Python

**Status:** aceito para este repositório. **Data:** 2026-12-05. Sem mudança de código.

## Contexto

`unoesc` (Python ≥ 3.10) é um cliente síncrono de `requests`: ~76 funções finas, `session` no primeiro argumento, retorno `dict`/`list`, `find_*` devolve `None`. Escrita devolve um dict com `dry_run=True` por padrão — a prévia já é o efeito descrito antes de rodar. Erros são `RuntimeError`/`ValueError`. Testes injetam `FakeMoodleSession`, sem rede. Não há fan-out.

O que o Effect-TS separa (valor, erro tipado, dependência, concorrência, retry, recurso) aqui já está partido em coisas pequenas. Falta nome de domínio no erro, não um runtime.

## Comparação

| Biblioteca | O que cobre | Por que não |
|---|---|---|
| `effect-python` 0.1.0a2 | `Effect[A,E,R]`, layers, retry, fibers | Alpha; exige Python ≥ 3.13; a API passa a ser `run_sync` |
| `pyfect` 0.2.1 (PyPI) | effects, `Option` | ≥ 3.13; o README se declara exploração inicial |
| [pyfect.dev](https://pyfect.dev) | porta Effect v4 (erros, layers, fibers) | Alpha; outro modelo de execução em cima de HTTP síncrono |
| `effectpy` 0.2.0 | async, `Scope`, `Cause` | Pacote pequeno (set/2025); puxa `anyio`+`aiohttp` e reescreve `requests` |
| `returns` | `Result`, `RequiresContext` | Cada chamada vira `Success`/`Failure`; dois canais de erro |
| `result` | `Result` estilo Rust | O mesmo custo, sem layers, retry ou concorrência |
| `dependency-injector` | container | A única dependência já é o 1º argumento |
| `anyio` | concorrência estruturada | Não há trabalho paralelo; escrita de nota/mensagem tem de ser sequencial |
| `tenacity` | retry / schedule | Cabe depois, só no login/SSO — não é um runtime |

O nome `effect` no PyPI é a biblioteca antiga de intent/performer, não o Effect-TS.

## Veredito

**Não adotar biblioteca. Aplicar o padrão aqui, sem `Result` na API pública.**

`Result` ou `Effect` obrigaria exemplos, README e chamadores a desembrulhar valor, e esconderia o dict de `dry_run` que a escrita já usa como prévia. `find_* -> None` já é o opcional.

Se este doc for seguido num PR posterior (só aí, com testes de sessão falsa):

1. Hierarquia curta (`UnoescError`, `LoginFailed`, `SessionExpired`, `NotFound`, `ParseError`) no lugar de `RuntimeError` genérico. `find_*` continua opcional.
2. `session` segue injetada. Sem container.
3. Retry só na borda de login/SSO expirado, com loop da stdlib. `tenacity` entra se a política ganhar espera, teto e filtro de exceção.
4. Cookie da sessão continua em arquivo modo `600`. Sem `Scope`.
5. Sem concorrência em lançamento de nota, mensagem ou presença.

Fora de escopo: apagar dado, desligar `dry_run`, chamar o portal de verdade.
