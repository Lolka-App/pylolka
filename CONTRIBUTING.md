## Contributing to Pycord

First off, thanks for taking the time to contribute. It makes the library substantially
better. :+1:

The following is a set of guidelines for contributing to the repository. These are
guidelines, not hard rules.

## This is too much to read! I want to ask a question!

Generally speaking questions are better suited in our resources below.

- The official support server: https://pycord.dev/discord
- [The FAQ in the documentation](https://docs.pycord.dev/en/master/faq.html)
- [StackOverflow's `pycord` tag](https://stackoverflow.com/questions/tagged/pycord)

Please try your best not to ask questions in our issue tracker. Most of them don't
belong there unless they provide value to a larger audience.

## Good Bug Reports

Please be aware of the following things when filing bug reports.

1. Don't open duplicate issues. Please search your issue to see if it has been asked
   already. Duplicate issues will be closed.
2. When filing a bug about exceptions or tracebacks, please include the _complete_
   traceback. Without the complete traceback the issue might be **unsolvable** and you
   will be asked to provide more information.
3. Make sure to provide enough information to make the issue workable. The issue
   template will generally walk you through the process but they are enumerated here as
   well:
   - A **summary** of your bug report. This is generally a quick sentence or two to
     describe the issue in human terms.
   - Guidance on **how to reproduce the issue**. Ideally, this should have a small code
     sample that allows us to run and see the issue for ourselves to debug. **Please
     make sure that the token is not displayed**. If you cannot provide a code snippet,
     then let us know what the steps were, how often it happens, etc.
   - Tell us **what you expected to happen**. That way we can meet that expectation.
   - Tell us **what actually happens**. What ends up happening in reality? It's not
     helpful to say "it fails" or "it doesn't work". Say _how_ it failed, do you get an
     exception? Does it hang? How are the expectations different from reality?
   - Tell us **information about your environment**. What version of Pycord are you
     using? How was it installed? What operating system are you running on? These are
     valuable questions and information that we use.

If the bug report is missing this information then it'll take us longer to fix the
issue. We will probably ask for clarification, and barring that if no response was given
then the issue will be closed.

## Submitting a Pull Request

Submitting a pull request is fairly simple, just make sure it focuses on a single aspect
and doesn't manage to have scope creep and it's probably good to go. It would be
incredibly lovely if the style is consistent to that found in the project. This project
follows PEP-8 guidelines (mostly) with a column limit of 120.

## Use of "type: ignore" comments

In some cases, it might be necessary to ignore type checker warnings for one reason or
another. If that is the case, it is **required** that a comment is left explaining why
you are deciding to ignore type checking warnings.

### Licensing

By submitting a pull request, you agree that; 1) You hold the copyright on all submitted
code inside said pull request; 2) You agree to transfer all rights to the owner of this
repository, and; 3) If you are found to be in fault with any of the above, we shall not
be held responsible in any way after the pull request has been merged.

## Git Commit Styling

Not following this guideline could lead to your pull being squashed for a cleaner commit
history

Some style guides we would recommend using in your pulls:

The [conventional commits](https://www.conventionalcommits.org/en/v1.0.0/) style is a
very widely used style and a good style to start with.

The [gitmoji](https://gitmoji.dev) style guide would make your pull look more lively and
different to others.

We don't limit nor deny your pulls when you're using another style although, please make
sure it is appropriate and makes sense in this library.


## Нативное ядро голоса (pylolka)

Голос работает на нативном ядре `lolka-voice` (закрытый репозиторий). В pylolka оно не отдельный пакет, а вложено в `lolka/voice/_lolka_voice/`: Python-слой исходниками и бинари под каждую платформу в `_native/<os>-<arch>[-musl]/_core.<cp310|cp311|abi3>.<so|pyd>`. Колесо получается `py3-none-any` с бинарями внутри, отдельных колёс по платформам нет. В git лежит всё, что вложено (каталог `lolka/voice/_lolka_voice`), кроме кэша Python; правила `.gitignore` открывают `MANIFEST.json`, `*.so` и `*.pyd`.

### Перевложить слой и бинари (одна команда)

    tools/vendor-voice.sh <checkout lolka-voice> <каталог с бинарями>

Каталог с бинарями - раскладка артефактов CI lolka-voice: `<os>-<arch>[-musl]/_core.<tag>.<so|pyd>`. Команда копирует Python-слой из `<checkout>/python/lolka_voice` в `lolka/voice/_lolka_voice/` (прежнее содержимое каталога удаляется), кладёт бинари в `_native/`, проверяет каждый бинарь (экспорты, пути сборочной машины, OPENSSLDIR), требует бинари всех платформ и пишет `MANIFEST.json` с версией, `source_commit` и sha256 каждого файла. После неё: `python -m pytest tests/voice`, затем коммит всего каталога.

Отладка без CI: `tools/binaries_from_wheels.py <каталог с колёсами> /tmp/lv-bin`, затем `tools/vendor-voice.sh <checkout> /tmp/lv-bin --allow-missing --no-verify`. Такой набор неполный: коммитить итоговый набор нужно из CI `lolka-voice`.

Набор бинарей в ветке пока неполный и временный: macos-arm64 и linux-aarch64, собраны локально. `linux-aarch64/_core.abi3.so` собран на Debian trixie и требует GLIBC_2.38. Полный набор (7 платформ по 3 тега) придёт из CI `lolka-voice`; до этого релиз собирать нельзя: `release.yml` падает на `LOLKA_RELEASE_CHECK=1`.

### Проверки

- `python -m pytest tests/voice` - тесты голоса на настоящем ядре (фейковые сессия и шлюз), в том числе `test_vendored_core.py` (файлы совпадают с манифестом; с `LOLKA_RELEASE_CHECK=1` требуется полный набор). Нужны `aiohttp`, `av`, `pytest`, `pytest-asyncio`.
- `tools/e2e-docker.sh node|rust` - e2e против изолированного SFU в контейнере (`PYTHON` - интерпретатор с установленной pylolka и `numpy`); `LOLKA_E2E_IDLE_SECONDS=300` для полной проверки простоя.
- `tools/bench-docker.sh node|rust -n 100` - замер 100 комнат в одном процессе при `--cpus 2`.
- Колесо и sdist: `python -m build`, затем `python tools/check_dist.py dist` (в release.yml с `--release`): колесо собирается из sdist, поэтому файл, потерянный в sdist (например, `.pyd` из-за `MANIFEST.in`), пропадает из обоих. `uv build --wheel .` собирает колесо из дерева и этого не ловит. Проверь и установку в чистый venv: `python -I -c "import lolka; from lolka.voice import _lolka_voice; print(_lolka_voice.build_info())"` вне каталога репозитория.
