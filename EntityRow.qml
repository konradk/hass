import QtQuick
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "controls"
import "Model.js" as Model

// One device in the panel list, shaped after bluetooth/Panel.qml's DeviceRow.
// The switch handles its own click, so on an expandable row the body is free
// to open the controls instead.
CursorSurface {
  id: row

  // Required-property delegates need to request the Repeater index by name.
  required property int index
  required property string entityId
  required property string sectionTitle
  required property string name
  required property string subtitle
  required property string badge
  required property string icon
  required property bool isOn
  required property bool pending
  required property bool available
  required property string control
  required property bool expandable
  required property string domain
  required property string rowKind
  required property string roomDeviceId
  required property string controlEntityId

  property var hass: null
  property QtObject bar: null
  property bool showIcon: true
  // Per-list: reserving always pushes every switch a chevron's width off the
  // edge, reserving never leaves them ragged.
  property bool reserveExpandSlot: false

  signal expandToggled()
  signal cursorRequested(int controlIndex)
  signal subviewRequested(string path)
  // An HA navigation tile may be backed by a switch. Opening it should
  // never send a command to the helper that supplies its status.
  readonly property var destination: hass ? hass.navigation.actions[entityId] : null
  readonly property var details: hass ? hass.navigation.settings[entityId] : null
  readonly property ClimateControls climate: expansion.item as ClimateControls

  property bool expanded: false
  property int expandedControlCursorIndex: -1
  readonly property int expandedControlCount: climate ? climate.selectorCount : 0
  readonly property bool expandedControlPopupOpen: !!climate && climate.popupOpen

  function containsBodyPoint(item, position) {
    return rowMouse.contains(rowMouse.mapFromItem(item, position))
  }

  function activateExpandedControl(index) {
    return !!climate && climate.activateSelector(index)
  }

  readonly property color fg: bar ? bar.foreground : Commons.Color.foreground
  readonly property string family: bar ? bar.fontFamily : Style.font.family
  readonly property color dim: Qt.darker(fg, 1.4)
  readonly property color inactive: Qt.darker(fg, 1.5)
  readonly property bool roomReading: row.rowKind === "room_reading"
  readonly property bool roomPinned: row.roomReading && row.hass !== null
    && row.hass.isRoomReadingPinned(row.roomDeviceId)
  readonly property string actionEntityId: row.roomReading
    ? row.controlEntityId : row.entityId

  foreground: fg
  // A fill of its own, or the controls run into the next device.
  current: expanded
  implicitHeight: layout.implicitHeight + Style.spacing.rowPaddingX

  readonly property bool actionable: !!destination || (available
    && (control !== "none" || expandable))

  readonly property string actionTooltip: {
    if (destination) return destination.title
    if (!actionable) return ""
    if (expandable) return row.expanded ? "Collapse" : "Show controls"
    switch (control) {
    case "toggle": return isOn ? "Turn off" : "Turn on"
    case "lock": return isOn ? "Unlock" : "Lock"
    case "activate": return Model.activateLabel(row.entity)
    default: return ""
    }
  }

  function bodyClicked() {
    if (destination) { subviewRequested(destination.path); return }
    if (!hass || !available) return
    if (expandable) expandToggled()
    else activate()
  }

  // Keyboard Enter. Stays on/off, because `e` already expands.
  function activate() {
    if (destination) { subviewRequested(destination.path); return }
    if (!hass || !available) return
    switch (control) {
    case "toggle": hass.toggleEntity(actionEntityId); break
    case "lock": hass.setLock(actionEntityId, !isOn); break
    case "activate": hass.activateScene(actionEntityId); break
    default: if (expandable) expandToggled()
    }
  }

  // stateRevision also re-evaluates bindings after nested attributes change.
  readonly property var entity: {
    if (!hass) return null
    hass.stateRevision
    return hass.entityFor(actionEntityId)
  }

  HoverHandler { id: rowHover }

  // Declared first so the buttons above keep their own clicks.
  MouseArea {
    id: rowMouse
    anchors.fill: parent
    anchors.topMargin: heading.visible ? heading.height + layout.spacing : 0
    hoverEnabled: true
    cursorShape: row.actionable ? Qt.PointingHandCursor : Qt.ArrowCursor
    onClicked: row.bodyClicked()
  }

  PanelToolTip {
    visible: row.actionTooltip !== "" && rowMouse.containsMouse
    text: row.actionTooltip
    fontFamily: row.family
  }

  Column {
    id: layout
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.verticalCenter: parent.verticalCenter
    anchors.leftMargin: Style.spacing.xl
    anchors.rightMargin: Style.spacing.xl
    spacing: Style.spacing.lg

    PanelSectionHeader {
      id: heading
      visible: row.sectionTitle !== ""
      width: parent.width
      text: row.sectionTitle.toUpperCase()
      elide: Text.ElideRight
      foreground: row.fg
      fontFamily: row.family
    }

    // ---------- main line ----------
    Item {
      visible: !row.roomReading
      height: visible ? implicitHeight : 0
      width: parent.width
      implicitHeight: Math.max(glyph.implicitHeight, labels.implicitHeight,
                               controlSlot.implicitHeight)

      Text {
        textFormat: Text.PlainText
        id: glyph
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        visible: row.showIcon
        width: row.showIcon ? implicitWidth : 0
        text: row.icon
        color: row.available && row.isOn ? row.fg : row.inactive
        font.family: row.family
        font.pixelSize: Style.font.heading
      }

      Column {
        id: labels
        anchors.left: glyph.right
        anchors.leftMargin: row.showIcon ? Style.spacing.xl : 0
        anchors.right: controlSlot.left
        anchors.rightMargin: Style.spacing.lg
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.spacing.xxs

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: row.name
          color: row.available ? row.fg : row.inactive
          font.family: row.family
          font.pixelSize: Style.font.body
          elide: Text.ElideRight
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          visible: row.subtitle.length > 0
          text: row.subtitle
          color: row.dim
          font.family: row.family
          font.pixelSize: Style.font.caption
          elide: Text.ElideRight
        }
      }

      // ---------- primary control + expander ----------
      Row {
        id: controlSlot
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.spacing.md

        Text {
          textFormat: Text.PlainText
          anchors.verticalCenter: parent.verticalCenter
          visible: row.control === "none"
          text: row.badge
          color: row.dim
          font.family: row.family
          font.pixelSize: Style.font.caption
          font.bold: true
        }

        Text {
          textFormat: Text.PlainText
          anchors.verticalCenter: parent.verticalCenter
          visible: !row.destination && row.control === "activate"
          text: "󰐊"                          // md-play
          color: row.available ? row.fg : row.inactive
          font.family: row.family
          font.pixelSize: Style.font.heading
        }

        Loader {
          anchors.verticalCenter: parent.verticalCenter
          active: !!row.details && !row.destination
          visible: active
          sourceComponent: PanelActionButton {
            iconText: "󰒓"
            tooltipText: row.details ? row.details.title : ""
            foreground: row.dim
            fontFamily: row.family
            onClicked: if (row.details) row.subviewRequested(row.details.path)
          }
        }

        ToggleSwitch {
          anchors.verticalCenter: parent.verticalCenter
          visible: !row.destination && (row.control === "toggle" || row.control === "lock")
          checked: row.isOn
          busy: row.pending
          // cursorRing follows `interactive`; left on it draws a ring on top
          // of the row's own highlight.
          interactive: true
          cursorRing: false
          foreground: row.fg
          onToggled: {
            if (!row.hass || !row.available) return
            if (row.control === "lock") row.hass.setLock(row.actionEntityId, !row.isOn)
            else row.hass.toggleEntity(row.actionEntityId)
          }
        }

        PanelActionButton {
          anchors.verticalCenter: parent.verticalCenter
          visible: !!row.destination || row.expandable || row.reserveExpandSlot
          enabled: !!row.destination || row.expandable
          opacity: enabled ? 1.0 : 0.0
          iconText: row.destination ? (Commons.I18n.rightToLeft ? "󰅁" : "󰅂")
            : row.expanded ? "󰅃" : "󰅀"
          tooltipText: row.destination ? row.destination.title : row.expanded ? "Collapse" : "Show controls"
          foreground: row.dim
          fontFamily: row.family
          onClicked: {
            if (row.destination) row.subviewRequested(row.destination.path)
            else row.expandToggled()
          }
        }
      }
    }

    Loader {
      id: roomReadingCard
      width: parent.width
      active: row.roomReading && row.hass !== null
      visible: active

      sourceComponent: Component {
        RoomReadingsCard {
          hass: row.hass
          deviceId: row.roomDeviceId
          bar: row.bar
          expanded: row.expanded
          pinned: row.roomPinned
          rowHovered: rowHover.hovered
          showIcon: row.showIcon
          showPanelPinOnHover: row.hass.showPanelPinOnHover
          onExpansionRequested: row.expandToggled()
          onPinRequested: row.hass.toggleRoomReadingPinned(row.roomDeviceId)
        }
      }
    }

    PanelSeparator {
      width: parent.width
      visible: expansion.active
      foreground: row.fg
    }

    // ---------- expanded controls ----------
    Loader {
      id: expansion
      width: parent.width
      // Unloaded on collapse so sliders and timers do not live on.
      active: row.expanded && row.expandable && row.hass !== null
      visible: active

      sourceComponent: {
        if (!row.expandable) return null
        switch (row.domain) {
        case "light": return lightControls
        case "media_player": return mediaControls
        case "climate": return climateControls
        case "cover": return coverControls
        default: return null
        }
      }
    }
  }

  // Wheel scrolling can put a different device under a stationary mouse.
  // Observe presses above the controls without taking their clicks or drags.
  Item {
    id: pressTarget
    anchors.fill: rowMouse
    PointHandler {
      acceptedButtons: Qt.LeftButton
      onActiveChanged: if (active) {
        row.cursorRequested(row.climate
          ? row.climate.hoveredSelectorIndex(pressTarget, point.position) : -1)
      }
    }
  }

  Component {
    id: lightControls
    LightControls {
      hass: row.hass; entityId: row.entityId; entity: row.entity; bar: row.bar
    }
  }

  Component {
    id: mediaControls
    MediaControls {
      hass: row.hass; entityId: row.entityId; entity: row.entity; bar: row.bar
    }
  }

  Component {
    id: climateControls
    ClimateControls {
      hass: row.hass; entityId: row.entityId; entity: row.entity; bar: row.bar
      selectorCursorIndex: row.expandedControlCursorIndex
    }
  }

  Component {
    id: coverControls
    CoverControls {
      hass: row.hass; entityId: row.entityId; entity: row.entity; bar: row.bar
    }
  }
}
