"""Start SeaV: ``python -m seav`` (the window), ``--api`` (one request of an assistant), ``--self-test``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="seav", description="SeaV, l'atelier pour fabriquer son CV")
    parser.add_argument(
        "--self-test",
        nargs="?",
        const=Path(),  # Path() (".") means: no report file, print only
        type=Path,
        metavar="RAPPORT",
        help="vérifier l'installation (ressources, Qt, impression de deux PDF) dans un dossier jetable, puis quitter",
    )
    parser.add_argument(
        "--api",
        nargs=2,
        type=Path,
        metavar=("DEMANDE", "REPONSE"),
        help="répondre à une demande d'assistant (deux fichiers JSON, voir docs/api-assistants.md), puis quitter",
    )
    parser.add_argument("--version", action="store_true", help="afficher le numéro de version, puis quitter")
    args, remaining = parser.parse_known_args(sys.argv[1:] if argv is None else argv[1:])
    if args.version:
        from . import __version__

        sys.stdout.write(f"{__version__}\n")  # no console in the windowed build: this is for `python -m seav`
        return 0
    if args.api is not None:
        from .api.agent import run

        return run(*args.api)
    if args.self_test is not None:
        from .selftest import self_test

        return self_test(None if args.self_test == Path() else args.self_test)
    qt_argv = [argv[0] if argv else sys.argv[0], *remaining]  # what is left is for Qt
    from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLockFile, Qt, QTranslator
    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import __version__, engine, migration, model, theme, workspace

    if sys.platform == "win32":  # own taskbar identity and icon instead of python.exe's
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(theme.APP_ID)
    # Qt WebEngine (PDF and preview) shares one OpenGL context between its windows: Qt asks to set this before the
    # application object exists.
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(qt_argv)
    app.setApplicationName(theme.APP_NAME)
    app.setApplicationVersion(__version__)
    translator = QTranslator()  # French standard buttons and colour dialog; English if the file is not shipped
    if translator.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    app.setStyle("Fusion")  # same rendering of the unstyled parts (dialogs) on every Windows theme
    app.setPalette(theme.palette())
    app.setWindowIcon(theme.app_icon())
    app.setStyleSheet(theme.stylesheet(theme.title_font()))
    home = workspace.default_root()
    try:  # the folder of Atelier CV is copied (never moved) the first time, before anything creates an empty one
        workspace.adopt_legacy_folder(home)
    except OSError as error:
        QMessageBox.critical(
            None,
            theme.APP_NAME,
            f"Vos données d’Atelier CV n’ont pas pu être copiées dans :\n{home}\n\n{error}\n\n"
            "Rien n’a été modifié : le dossier d’Atelier CV est intact. Libérez de la place ou fermez ce qui le "
            "bloque, puis relancez SeaV.",
        )
        return 1

    def cannot_prepare(error: OSError) -> None:
        QMessageBox.critical(
            None,
            theme.APP_NAME,
            f"Impossible de préparer le dossier de travail :\n{home}\n\n{error}\n\n"
            "Vérifiez que vous pouvez écrire dans ce dossier (la protection contre les ransomwares de Windows ou "
            "un antivirus peut le bloquer). Vous pouvez aussi choisir un autre dossier avec la variable "
            f"d’environnement {workspace.HOME_VARIABLE}.",
        )

    try:
        home.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        cannot_prepare(error)
        return 1
    # The lock comes first: the conversion of a v1 folder (done by set_root) must never run twice at once, and two
    # windows on the same files would overwrite each other.
    lock = QLockFile(str(home / ".seav.lock"))
    if not lock.tryLock(100):
        if lock.error() == QLockFile.LockError.LockFailedError:
            QMessageBox.information(None, theme.APP_NAME, f"{theme.APP_NAME} est déjà ouvert sur ce dossier.")
            return 0
        QMessageBox.critical(
            None,
            theme.APP_NAME,
            f"Impossible d’écrire dans le dossier de travail :\n{home}\n\n"
            "Vérifiez les droits d’accès à ce dossier (ou la protection contre les ransomwares de Windows).",
        )
        return 1
    try:  # an older folder is converted BEFORE the window: the language of its texts is asked, never guessed
        from .language_dialog import ask_library_language

        if not workspace.convert_if_needed(home, ask_library_language):
            lock.unlock()  # cancelled: no file was changed
            return 0
        root = engine.set_root(home)
    except OSError as error:
        cannot_prepare(error)
        lock.unlock()
        return 1
    except (
        migration.MigrationError,
        model.ModelError,
    ) as error:  # a conversion failed (old files intact) or a newer format
        QMessageBox.critical(None, theme.APP_NAME, str(error))
        lock.unlock()
        return 1
    from .window import MainWindow

    notice, code = "", 0
    while True:  # one window per workspace: the demonstration and the reload after an import open the next one here
        try:
            window = MainWindow(notice)
        except model.ModelError as error:  # the message is French, names the file, and is enough
            QMessageBox.critical(None, theme.APP_NAME, f"Impossible d’ouvrir vos fichiers dans {root}.\n\n{error}")
            code = 1
            break
        except Exception as error:  # noqa: BLE001 - damaged YAML file or missing resource: say it, do not crash
            QMessageBox.critical(
                None,
                theme.APP_NAME,
                f"Impossible d’ouvrir vos fichiers dans {root}.\n\n{error}\n\n"
                "Si vous avez modifié un fichier à la main, vérifiez-le ou récupérez une copie dans le dossier backups.",
            )
            code = 1
            break
        window.show()
        window.offer_recovery()
        code = app.exec()
        request, notice = window.switch_request, window.next_notice
        try:
            if request == "demo":  # the lock on the real folder stays held: no second instance can open it meanwhile
                root = engine.set_root(workspace.prepare_demo(home))
            elif request == "real":
                root = engine.set_root(home)
            elif request != "reload":
                break
        except (OSError, migration.MigrationError, model.ModelError) as error:
            QMessageBox.critical(None, theme.APP_NAME, f"Impossible de changer de dossier :\n{error}")
            engine.set_root(home)
            code = 1
            break
    lock.unlock()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
