import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Dialog {
    id: dialog
    required property QtObject studio
    anchors.centerIn: Overlay.overlay
    title: "Crop source"
    modal: true
    width: Math.min(840, Overlay.overlay ? Overlay.overlay.width - 48 : 840)
    height: Math.min(650, Overlay.overlay ? Overlay.overlay.height - 48 : 650)
    standardButtons: Dialog.Apply | Dialog.Cancel
    property var bounds: [0, 0, 1, 1]
    Component.onCompleted: standardButton(Dialog.Apply).objectName = "applyCrop"

    function start() {
        let current = studio.initCrop()
        if (current.length === 4) {
            bounds = current
            open()
        }
    }
    onApplied: {
        if ((bounds[2] - bounds[0]) * frame.paintedWidth < 2 ||
            (bounds[3] - bounds[1]) * frame.paintedHeight < 2)
            return
        studio.crop(bounds[0], bounds[1], bounds[2], bounds[3])
        close()
    }
    onClosed: studio.releaseCrop()
    contentItem: ColumnLayout {
        Label { text: "Drag a rectangle on the original image." }
        Image {
            id: frame
            objectName: "cropFrame"
            Layout.fillWidth: true
            Layout.fillHeight: true
            fillMode: Image.PreserveAspectFit
            cache: false
            source: dialog.visible ? "image://workspace/crop" : ""
            Rectangle {
                id: surface
                x: (parent.width - width) / 2
                y: (parent.height - height) / 2
                width: frame.paintedWidth
                height: frame.paintedHeight
                color: "transparent"
                Rectangle {
                    x: dialog.bounds[0] * surface.width
                    y: dialog.bounds[1] * surface.height
                    width: (dialog.bounds[2] - dialog.bounds[0]) * surface.width
                    height: (dialog.bounds[3] - dialog.bounds[1]) * surface.height
                    color: "transparent"
                    border.width: 2
                    border.color: "#e6e1da"
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.CrossCursor
                    property real startX
                    property real startY
                    onPressed: mouse => {
                        startX = mouse.x / width
                        startY = mouse.y / height
                    }
                    onPositionChanged: mouse => {
                        if (!pressed)
                            return
                        let x = Math.max(0, Math.min(1, mouse.x / width))
                        let y = Math.max(0, Math.min(1, mouse.y / height))
                        dialog.bounds = [Math.min(x, startX), Math.min(y, startY),
                                         Math.max(x, startX), Math.max(y, startY)]
                    }
                }
            }
        }
    }
}
