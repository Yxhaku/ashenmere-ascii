from pathlib import PurePath

from PyInstaller.utils.hooks.qt import add_qt6_dependencies, pyside6_library_info

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)

# The release does not enable QML debugging or profiling.
binaries = [entry for entry in binaries if PurePath(entry[1]).name != 'qmltooling']

# The application selects Basic and uses native Windows or Qt Quick file dialogs.
modules = {
    'Qt/labs/folderlistmodel', 'QtQml', 'QtQml/Models', 'QtQml/WorkerScript',
    'QtQuick', 'QtQuick/Window', 'QtQuick/Layouts', 'QtQuick/Templates',
    'QtQuick/Shapes', 'QtQuick/Controls', 'QtQuick/Controls/impl',
    'QtQuick/Controls/Basic', 'QtQuick/Controls/Basic/impl',
    'QtQuick/Dialogs', 'QtQuick/Dialogs/quickimpl',
}


def used_qml(entry):
    destination = PurePath(entry[1]).parts
    module = '/'.join(destination[destination.index('qml') + 1:])
    return module in modules


qml_binaries, qml_datas = pyside6_library_info.collect_qtqml_files()
binaries += [entry for entry in qml_binaries if used_qml(entry)]
datas += [entry for entry in qml_datas if used_qml(entry)]
