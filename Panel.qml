import QtQuick
import QtQuick.Controls
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model
import "PanelState.js" as PanelState

// Bar button plus popup panel. Owns the keyboard cursor and the tab selection;
// the service owns the devices and the connection.
Panel {
  id: root
  moduleName: "hass"
  ipcTarget: "hass"
  // ShellIpc hands this target to one live widget across all monitors.
  // Keep the regular panel methods alongside the HA-specific commands.
  manageIpc: false

  readonly property var hass: bar && bar.shell ? bar.shell.serviceFor("hass") : null
  readonly property bool serviceReady: hass !== null
  readonly property string phase: serviceReady ? hass.phase : "idle"

  property string expandedEntityId: ""
  // Pins define the state when the panel opens. This session-only list lets
  // the user collapse a pinned row without changing that saved default.
  property var collapsedPinnedRows: []

  // One cursor for keyboard and mouse, per the CursorSurface contract.
  // Dormant until a key is pressed.
  property int cursorIndex: 0
  property bool cursorActive: false
  property int expandedControlCursorIndex: -1

  readonly property int rowCount: serviceReady ? hass.rows.count : 0
  readonly property bool hasDevices: serviceReady && hass.hasDevices
  readonly property var tabs: serviceReady ? hass.tabs : []
  readonly property var pageTitles: serviceReady ? hass.navigation.titles : []
  readonly property var pageButtons: serviceReady ? hass.navigation.buttons : []
  property var returnPositions: []
  property var pendingScroll: null
  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // The service can replace a page while the panel stays open. A row index
  // must never carry over to a different device or action on the new page.
  readonly property string pageKey: serviceReady ? JSON.stringify([
    hasDevices, hass.viewScope, hass.effectiveTab, hass.subviewTrail, hass.entityIdsForActiveTab(),
    hass.navigation.links, Object.keys(hass.navigation.blocked)
  ]) : ""
  onPageKeyChanged: if (opened) {
    returnPositions = []
    cursorActive = false
    resetTabCursor()
  }

  onOpenedChanged: if (opened) {
    Qt.callLater(tabScroll.reveal)
  } else {
    if (serviceReady) hass.leaveSubview(true)
    returnPositions = []
    collapsedPinnedRows = []
    cursorActive = false
    resetTabCursor()
  }

  function expansionKey(rowKind, entityId, roomDeviceId) {
    return PanelState.rowKey(rowKind, entityId, roomDeviceId)
  }

  function pinnedExpansionVisible(rowKind, entityId, roomDeviceId) {
    var pinned = rowKind === "room_reading" && serviceReady
      && hass.isRoomReadingPinned(roomDeviceId)
    return PanelState.pinnedVisible(
      pinned, collapsedPinnedRows,
      expansionKey(rowKind, entityId, roomDeviceId))
  }

  function toggleRowExpansion(rowKind, entityId, roomDeviceId,
                              currentlyExpanded, pinned) {
    var next = PanelState.toggle(
      collapsedPinnedRows, expandedEntityId,
      expansionKey(rowKind, entityId, roomDeviceId), entityId,
      currentlyExpanded, pinned)
    collapsedPinnedRows = next.collapsedPinnedRows
    expandedEntityId = next.expandedEntityId
    expandedControlCursorIndex = -1
  }

  function moveCursor(delta) {
    if (rowCount === 0 || delta === 0) return
    var currentPosition = 0
    var total = 0
    for (var i = 0; i < rowCount; i++) {
      var item = entityRepeater.itemAt(i)
      var controls = item && item.expanded ? item.expandedControlCount : 0
      if (i === cursorIndex) {
        var controlOffset = root.expandedControlCursorIndex >= 0
          && root.expandedControlCursorIndex < controls
          ? root.expandedControlCursorIndex + 1 : 0
        currentPosition = total + controlOffset
      }
      total += 1 + controls
    }

    var nextPosition = Math.max(0, Math.min(total - 1, currentPosition + delta))
    if (nextPosition === currentPosition) return
    for (var rowIndex = 0; rowIndex < rowCount; rowIndex++) {
      var row = entityRepeater.itemAt(rowIndex)
      var rowControls = row && row.expanded ? row.expandedControlCount : 0
      if (nextPosition === 0) {
        cursorIndex = rowIndex
        expandedControlCursorIndex = -1
        return
      }
      if (nextPosition <= rowControls) {
        cursorIndex = rowIndex
        expandedControlCursorIndex = nextPosition - 1
        return
      }
      nextPosition -= 1 + rowControls
    }
  }

  function moveCursorH(delta) {
    var item = currentRow()
    if (!item || root.expandedControlCursorIndex < 0) {
      root.switchTab(delta)
      return
    }
    root.expandedControlCursorIndex = Math.max(
      0, Math.min(item.expandedControlCount - 1,
                  root.expandedControlCursorIndex + delta))
  }

  function switchTab(delta) {
    if (!serviceReady || tabs.length < 2) return
    var current = 0
    for (var i = 0; i < tabs.length; i++) {
      if (tabs[i].id === hass.effectiveTab) { current = i; break }
    }
    var next = (current + delta + tabs.length) % tabs.length
    selectTab(tabs[next].id)
  }

  function selectTab(tabId) {
    if (!serviceReady) return
    const active = cursorActive
    returnPositions = []
    hass.setActiveTab(tabId)
    resetTabCursor()
    cursorActive = active
  }

  function visit(path) {
    const depth = pageTitles.length
    const row = currentRow()
    const flick = listScroller.contentItem
    const positions = returnPositions
    // A wheel scroll can leave the keyboard selection outside the viewport.
    // Restoring that selection would scroll back to an unrelated device.
    const active = cursorActive && row && row.y >= flick.contentY
      && row.y + row.height <= flick.contentY + flick.height
    const position = { page: pageKey, id: row ? row.entityId : "", active: !!active,
                       y: flick.contentY }
    if (!serviceReady || !hass.openSubview(path)) return
    if (pageTitles.length <= depth) { restorePosition(positions); return }
    const next = positions.slice(0, depth)
    next[depth] = position
    returnPositions = next
  }

  function back() {
    const positions = returnPositions
    if (!serviceReady || !hass.leaveSubview(false)) { close(); return }
    restorePosition(positions)
  }

  function restorePosition(positions) {
    const previous = positions[pageTitles.length]
    returnPositions = positions.slice(0, pageTitles.length)
    if (!previous || previous.page !== pageKey) return
    // The first pass may still be missing the subtitle height of new rows.
    // Retry once those nested layouts have reached the scroll view.
    pendingScroll = previous
    Qt.callLater(restoreScroll, true)
    const index = hass.entityIdsForActiveTab().indexOf(previous.id)
    if (index >= 0) {
      cursorIndex = index
      cursorActive = previous.active
    }
  }

  function restoreScroll(retry) {
    if (!pendingScroll) return
    rowsColumn.forceLayout()
    const flick = listScroller.contentItem
    Util.clampContentY(flick, pendingScroll.y)
    if (retry && flick.contentY < pendingScroll.y) Qt.callLater(restoreScroll, false)
    else pendingScroll = null
  }

  function openLink() {
    const row = cursorActive && currentRow()
    const link = row && (row.destination || row.details)
    if (link) {
      if (revealCursor()) visit(link.path)
    } else if (pageButtons.length === 1) visit(pageButtons[0].path)
    else if (pageButtons.length > 1) pageMenu.open()
  }

  function resetTabCursor() {
    pendingScroll = null
    pageMenu.close()
    cursorIndex = 0
    expandedControlCursorIndex = -1
    expandedEntityId = ""
    // A selector from the previous tab may have left focus in the ScrollView.
    if (opened) keyCatcher.forceActiveFocus()
    const flick = listScroller.contentItem
    flick.cancelFlick()
    flick.contentY = flick.originY
  }

  function currentRow() {
    var items = entityRepeater.count
    if (cursorIndex < 0 || cursorIndex >= items) return null
    return entityRepeater.itemAt(cursorIndex)
  }

  // After a mouse scroll, Enter on an off-screen device should only
  // reveal it. A second press can operate the now visible control.
  function revealCursor() {
    const row = currentRow()
    const flick = listScroller.contentItem
    if (!row || !row.visible || flick.height <= 0) return false
    rowsColumn.forceLayout()
    const y = Math.min(row.y, Math.max(flick.contentY, row.y + row.height - flick.height))
    if (Math.abs(flick.contentY - y) < 0.5) return true
    flick.cancelFlick()
    Util.clampContentY(flick, y)
    return false
  }

  readonly property bool expandedControlPopupOpen: {
    if (!root.expandedEntityId) return false
    for (var i = 0; i < entityRepeater.count; i++) {
      var item = entityRepeater.itemAt(i)
      if (item && item.entityId === root.expandedEntityId) {
        return item.expandedControlPopupOpen
      }
    }
    return false
  }

  // A full state refresh may destroy the open selector with its delegate.
  onExpandedControlPopupOpenChanged: {
    if (!expandedControlPopupOpen && opened && !pageMenu.popupOpen) keyCatcher.forceActiveFocus()
  }

  function activateCursor() {
    if (!revealCursor()) return
    var item = currentRow()
    if (root.expandedControlCursorIndex >= 0) {
      item.activateExpandedControl(root.expandedControlCursorIndex)
    } else {
      item.activate()
    }
  }

  // A separate plugin surface, so it goes through the shell. The popup closes
  // first because the overlay takes exclusive keyboard focus.
  function openSettings(tab) {
    if (!bar || !bar.shell || typeof bar.shell.summon !== "function") return
    close()
    bar.shell.summon("hass", JSON.stringify({ tab: tab || "connection" }))
  }

  function expandCursor() {
    if (!revealCursor()) return
    var item = currentRow()
    if (!item.expandable || item.destination) return
    root.toggleRowExpansion(item.rowKind, item.entityId, item.roomDeviceId,
                            item.expanded, item.roomPinned)
  }

  // Colour carries the state, so the button never changes width.
  readonly property string icon: Model.BRAND_ICON

  readonly property color iconColor: {
    var base = bar ? bar.barForeground : Commons.Color.foreground
    return phase === "connected" ? base : Qt.darker(base, 1.5)
  }

  // From the bar, as in every built-in panel, not the global defaults.
  readonly property color fg: bar ? bar.foreground : Commons.Color.foreground
  readonly property string family: bar ? bar.fontFamily : Style.font.family
  readonly property color dim: Qt.darker(fg, 1.4)
  readonly property color hoverFill: Style.hoverFillFor(fg, Commons.Color.accent)
  readonly property color selectedFill: Style.selectedFillFor(fg, Commons.Color.accent)

  // The hero says which state; the body below says why. The full error here
  // would duplicate it and truncate at hero width.
  readonly property string heroMeta: {
    if (!serviceReady) return "Service unavailable"
    if (!hass.configured) return "Not connected"
    switch (phase) {
    case "connected":
      return (hass.demoMode ? "Demo · " : "") + hass.activitySummary
    case "connecting": return hass.lastError ? "Retrying" : "Connecting…"
    case "error": return "Disconnected"
    default: return "Idle"
    }
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  ShellIpc {
    target: root.ipcTarget

    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }

    function status(): string {
      if (!root.serviceReady) return "service: UNREACHABLE"
      return "phase=" + root.hass.phase
        + " configured=" + root.hass.configured
        + " demo=" + root.hass.demoMode
        + " entities=" + Object.keys(root.hass.states).length
        + " rows=" + root.hass.rows.count
        + (root.hass.lastError ? " error=" + root.hass.lastError : "")
    }

    function refresh(): void {
      if (root.serviceReady) root.hass.refresh()
    }

    //   bind = SUPER, L, exec, omarchy-shell hass toggleEntity light.desk
    // Goes through the row's own primary action, so a lock locks and a scene
    // activates rather than being reported as not toggleable.
    function toggleEntity(entityId: string): string {
      if (!root.serviceReady) return "service unavailable"
      if (!root.hass.entityFor(entityId)) return "unknown entity " + entityId
      return root.hass.activateEntity(entityId)
        ? "ok" : (root.hass.lastError || "entity isn't toggleable")
    }

    function activate(entityId: string): string {
      if (!root.serviceReady) return "service unavailable"
      if (!root.hass.entityFor(entityId)) return "unknown entity " + entityId
      return root.hass.activateScene(entityId)
        ? "ok" : (root.hass.lastError || "entity isn't activatable")
    }

    //   bind = SUPER, T, exec, omarchy-shell hass expand climate.hallway
    function expand(entityId: string): string {
      if (!root.serviceReady) return "service unavailable"
      var entity = root.hass.entityFor(entityId)
      if (!entity) return "unknown entity " + entityId
      if (!Model.isExpandable(entity)) return "entity has no expandable controls"
      root.expandedEntityId = entityId
      root.open()
      return "ok"
    }

    function favorite(entityId: string): string {
      if (!root.serviceReady) return "service unavailable"
      if (!root.hass.entityFor(entityId)) return "unknown entity " + entityId
      // Read before the write: the new state lands only after applyConfig.
      var was = root.hass.isFavorite(entityId)
      root.hass.toggleFavorite(entityId)
      return was ? "removed" : "added"
    }

    // Separate no-arg calls because IpcHandler makes declared
    // arguments mandatory, so `settings` alone would refuse to run.
    function settings(): void { root.openSettings("connection") }
    function devices(): void { root.openSettings("entities") }
    function views(): void { root.openSettings("views") }

    // Attributes are redacted, not dumped whole. A camera carries a live
    // `access_token`, a device_tracker carries GPS coordinates, and
    // `entity_picture` is a signed URL — this output is what people paste
    // into bug reports, so it must not be the easy way to leak any of them.
    function entityState(entityId: string): string {
      if (!root.serviceReady) return "service unavailable"
      var entity = root.hass.entityFor(entityId)
      if (!entity) return "unknown entity " + entityId
      return entity.state + " " + JSON.stringify(Model.redactAttributes(entity))
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.icon
    foreground: root.iconColor
    // `active` paints with the bar's urgent colour.
    active: root.phase === "error"
    onPressed: root.toggle()
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(380))
    contentHeight: panel.fittedContentHeight(column.implicitHeight)

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      // An open dropdown owns j/k, arrows, Enter, and Escape.
      blocked: root.expandedControlPopupOpen || pageMenu.popupOpen
      onCloseRequested: root.back()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onMoveRequested: function(dx, dy) {
        // The first key press only wakes the cursor.
        if (!root.cursorActive) root.cursorActive = true
        else if (dy !== 0) root.moveCursor(dy)
        else if (dx !== 0) root.moveCursorH(dx)
        root.revealCursor()
      }
      onActivateRequested: if (root.cursorActive) root.activateCursor()
      onTextKey: function(key) {
        var lower = String(key).toLowerCase()
        if (lower === "r" && root.serviceReady) root.hass.refresh()
        else if (lower === "e" && root.cursorActive) root.expandCursor()
        else if (lower === "s") root.openSettings("connection")
        else if (lower === "v") root.openSettings("views")
        else if (lower === "o") root.openLink()
      }

      Column {
        id: column
        anchors.fill: parent
        spacing: Style.spacing.panelGap

        // ---------- hero: mark · title · status ----------
        PanelHero {
          width: parent.width
          title: "Home Assistant"
          meta: root.heroMeta
          foreground: root.fg
          fontFamily: root.family
          iconOpacity: root.phase === "connected" ? 1.0 : 0.55

          iconComponent: Text {
            textFormat: Text.PlainText
            text: Model.BRAND_ICON
            color: root.phase === "error" ? Commons.Color.urgent : root.fg
            font.family: root.family
            font.pixelSize: Style.font.display
          }

          trailingControl: Component {
            Row {
              spacing: Style.spacing.md

              PanelActionButton {
                readonly property var view: root.serviceReady ? root.hass.activeView : null
                readonly property bool asTabs: !!view && view.layout === "tabs"
                visible: !!view && view.sections.length > 1 && !root.pageTitles.length
                iconText: asTabs ? "󰕲" : "󰓩"  // md-view_list / md-tab
                tooltipText: strings.t(asTabs ? "views.asSections" : "views.asTabs")
                foreground: root.dim
                fontFamily: root.family
                onClicked: {
                  if (root.hass.setViewLayout(view.id, asTabs ? "sections" : "tabs"))
                    root.resetTabCursor()
                }
              }

              PanelActionButton {
                iconText: "󰒓"                  // md-cog
                tooltipText: "Settings"
                foreground: root.dim
                fontFamily: root.family
                onClicked: root.openSettings("connection")
              }
            }
          }
        }

        PanelSeparator { width: parent.width; foreground: root.fg }

        // ---------- tabs ----------
        Item {
          id: tabStrip
          width: parent.width
          visible: root.tabs.length > 1 && root.hasDevices && !root.pageTitles.length
          implicitHeight: Math.max(tabGroup.implicitHeight, previousTab.height)
          readonly property bool overflow: tabGroup.implicitWidth > width
          readonly property real inset: previousTab.width + Style.spacing.sm

          PanelActionButton {
            id: previousTab
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            visible: tabStrip.overflow
            iconText: Commons.I18n.rightToLeft ? "󰅂" : "󰅁"
            tooltipText: strings.t("views.previousTab")
            foreground: root.fg
            fontFamily: root.family
            onClicked: root.switchTab(-1)
          }

          PanelActionButton {
            id: nextTab
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            visible: tabStrip.overflow
            iconText: Commons.I18n.rightToLeft ? "󰅁" : "󰅂"
            tooltipText: strings.t("views.nextTab")
            foreground: root.fg
            fontFamily: root.family
            onClicked: root.switchTab(1)
          }

          Flickable {
            id: tabScroll
            anchors.centerIn: parent
            width: Math.max(0, parent.width - (tabStrip.overflow ? 2 * tabStrip.inset : 0))
            height: tabGroup.implicitHeight
            contentWidth: tabGroup.implicitWidth
            contentHeight: height
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.HorizontalFlick
            clip: true
            readonly property string activeId: root.serviceReady ? root.hass.effectiveTab : ""

            // Tab selection can rebuild the whole model. Wait until the Row
            // has positioned the new chips before measuring the selected one.
            function reveal() {
              if (!visible || !tabStrip.overflow) return
              tabGroup.forceLayout()
              for (let i = 0; i < tabButtons.count; i++) {
                const chip = tabButtons.itemAt(i)
                if (!chip || !chip.selected) continue
                contentX = Math.min(chip.x, Math.max(contentX, chip.x + chip.width - width))
                break
              }
            }
            onActiveIdChanged: Qt.callLater(tabScroll.reveal)
            onVisibleChanged: if (visible) Qt.callLater(tabScroll.reveal)
            onWidthChanged: Qt.callLater(tabScroll.reveal)
            onContentWidthChanged: Qt.callLater(tabScroll.reveal)

            WheelHandler {
              enabled: tabStrip.overflow
              target: null
              onWheel: function(event) {
                var dy = event.pixelDelta.y || event.angleDelta.y * Style.space(80) / 120
                var offset = tabScroll.contentX + (Commons.I18n.rightToLeft ? dy : -dy)
                tabScroll.contentX = Math.max(0, Math.min(tabScroll.contentWidth - tabScroll.width, offset))
              }
            }

            Row {
              id: tabGroup
              spacing: Style.spacing.md
              Repeater {
                id: tabButtons
                model: root.tabs
                delegate: Button {
                  required property var modelData
                  width: Math.min(implicitWidth, Style.space(200),
                                  Math.max(0, tabStrip.width - 2 * tabStrip.inset))
                  text: modelData.title
                  selected: tabScroll.activeId === modelData.id
                  bordered: true
                  foreground: root.fg
                  fontFamily: root.family
                  fontSize: Style.font.caption
                  onClicked: {
                    root.selectTab(modelData.id)
                    Qt.callLater(tabScroll.reveal)
                  }
                }
              }
            }
          }
        }

        // A linked page temporarily replaces the tab strip. The return
        // target is the section the user came from, even in split mode.
        Item {
          width: parent.width
          visible: root.pageTitles.length > 0 && root.hasDevices
          implicitHeight: Math.max(backButton.height, pageTitle.implicitHeight)
          PanelActionButton {
            id: backButton
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            iconText: Commons.I18n.rightToLeft ? "󰅂" : "󰅁"
            tooltipText: strings.t("views.back").arg(root.pageTitles.length > 1
              ? root.pageTitles[root.pageTitles.length - 2]
              : root.serviceReady && root.hass.currentTab ? root.hass.currentTab.title : "")
            fontFamily: root.family
            foreground: root.fg
            onClicked: root.back()
          }
          Text {
            id: pageTitle
            anchors { left: backButton.right; leftMargin: Style.spacing.md
                      right: parent.right; verticalCenter: parent.verticalCenter }
            textFormat: Text.PlainText
            text: root.pageTitles[root.pageTitles.length - 1] || ""
            elide: Text.ElideRight
            color: root.fg
            font.family: root.family
            font.pixelSize: Style.font.subtitle
            font.bold: true
          }
        }

        Button {
          width: parent.width
          visible: root.hasDevices && root.pageButtons.length === 1
          text: root.pageButtons.length ? root.pageButtons[0].title : ""
          iconText: Commons.I18n.rightToLeft ? "󰅁" : "󰅂"
          bordered: true
          foreground: root.fg
          fontFamily: root.family
          fontSize: Style.font.bodySmall
          onClicked: if (root.pageButtons.length === 1) root.visit(root.pageButtons[0].path)
        }

        Dropdown {
          id: pageMenu
          width: parent.width
          visible: root.hasDevices && root.pageButtons.length > 1
          showLabel: false
          foreground: root.fg
          fontFamily: root.family
          options: root.pageButtons.map(function(link) {
            return { value: link.path, label: link.title }
          })
          Binding on value {
            value: strings.t("views.openSubviews").arg(Commons.I18n.formatNumber(root.pageButtons.length))
          }
          onChanged: function(value) { root.visit(value) }
          onPopupOpenChanged: if (!popupOpen && root.opened) keyCatcher.forceActiveFocus()
        }

        // With tabs on screen the group already names the section.
        PanelSectionHeader {
          width: parent.width
          visible: root.tabs.length <= 1 && !root.pageTitles.length && root.rowCount > 0 && root.hasDevices
          text: "DEVICES"
          foreground: root.fg
          fontFamily: root.family
        }

        // ---------- body ----------
        Column {
          width: parent.width
          visible: !root.serviceReady || !root.hass.configured
          spacing: Style.spacing.xl

          Text {
            textFormat: Text.PlainText
            width: parent.width
            text: !root.serviceReady
              ? "The Home Assistant service did not start."
              : "Connect to your Home Assistant, or try the demo house first."
            wrapMode: Text.WordWrap
            color: root.dim
            font.family: root.family
            font.pixelSize: Style.font.bodySmall
          }

          Button {
            visible: root.serviceReady
            bordered: true
            text: "Open settings"
            foreground: root.fg
            fontFamily: root.family
            onClicked: root.openSettings("connection")
          }
        }

        // Configured but holding nothing. Rendering favorites anyway gives a
        // column of nameless "Unavailable" rows and no way out.
        Column {
          width: parent.width
          visible: root.serviceReady && root.hass.configured && !root.hasDevices
          spacing: Style.spacing.xl

          Text {
            textFormat: Text.PlainText
            width: parent.width
            // The credential layer states the condition; the way out is named
            // here, where settings is somewhere else. The settings overlay
            // shows the same lastError without this, since telling a reader
            // who is already in settings to open settings is noise.
            text: {
              if (root.phase !== "connecting" && root.phase !== "error")
                return "Not connected."
              var reason = root.hass.lastError || "Cannot reach Home Assistant."
              return root.hass.lastErrorKind === "credential"
                ? reason + " Open settings to connect."
                : reason
            }
            wrapMode: Text.WordWrap
            color: root.dim
            font.family: root.family
            font.pixelSize: Style.font.bodySmall
          }

          Row {
            spacing: Style.spacing.lg

            Button {
              bordered: true
              text: "Settings"
              foreground: root.fg
              fontFamily: root.family
              onClicked: root.openSettings("connection")
            }

            Button {
              visible: root.serviceReady && root.phase === "idle"
                && !root.hass.tokenClearPending && !root.hass.removalSaveFailed
              bordered: true
              text: "Retry"
              foreground: root.fg
              fontFamily: root.family
              onClicked: root.hass.retryConnection()
            }
          }
        }

        Column {
          width: parent.width
          visible: root.serviceReady && root.hass.configured
            && root.hasDevices && root.rowCount === 0 && !root.pageButtons.length
          spacing: Style.spacing.xl

          Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "No devices picked yet."
            wrapMode: Text.WordWrap
            color: root.dim
            font.family: root.family
            font.pixelSize: Style.font.bodySmall
          }

          Button {
            bordered: true
            text: "Choose devices"
            foreground: root.fg
            fontFamily: root.family
            onClicked: root.openSettings("entities")
          }
        }

        ScrollView {
          id: listScroller
          visible: root.serviceReady && root.rowCount > 0 && root.hasDevices
          width: parent.width
          implicitHeight: Math.min(rowsColumn.implicitHeight, Style.space(420))
          clip: true
          ScrollBar.vertical.policy: ScrollBar.AsNeeded

          Column {
            id: rowsColumn
            width: listScroller.availableWidth
            spacing: Style.spacing.hairline
            // A new tab or expanded controls can finish sizing after the key press.
            onImplicitHeightChanged: if (root.cursorActive) Qt.callLater(root.revealCursor)

            // Track the whole window. A longer tab can grow under a pointer
            // which never entered the previous list. A synthetic hover from
            // that resize or a scroll must not steal keyboard selection.
            HoverHandler {
              parent: keyCatcher.Window.window ? keyCatcher.Window.window.contentItem : keyCatcher
              enabled: root.opened
              property point lastPosition: Qt.point(-1, -1)
              onPointChanged: {
                const pos = point.scenePosition
                if (!hovered || (pos.x === lastPosition.x && pos.y === lastPosition.y)) return
                lastPosition = pos
                if (!listScroller.visible || root.expandedControlPopupOpen || pageMenu.popupOpen
                    || !listScroller.contains(listScroller.mapFromItem(null, pos))) return
                const local = rowsColumn.mapFromItem(null, pos)
                const row = rowsColumn.childAt(local.x, local.y) as EntityRow
                if (!row || !row.containsBodyPoint(rowsColumn, local)) return
                const control = row.climate
                  ? row.climate.hoveredSelectorIndex(rowsColumn, local) : -1
                row.cursorRequested(control)
              }
            }

            Repeater {
              id: entityRepeater
              model: root.serviceReady ? root.hass.rows : null
              delegate: EntityRow {
                width: rowsColumn.width
                onSubviewRequested: function(path) { root.visit(path) }
                hass: root.hass
                bar: root.bar
                fill: root.hoverFill
                currentFill: root.selectedFill
                showIcon: root.serviceReady ? root.hass.showEntityIcons : true
                reserveExpandSlot: root.serviceReady ? root.hass.rowsHaveExpandable : false
                hasCursor: root.cursorActive && root.cursorIndex === index
                  && root.expandedControlCursorIndex < 0
                expanded: root.pinnedExpansionVisible(
                  rowKind, entityId, roomDeviceId)
                  || root.expandedEntityId === entityId
                expandedControlCursorIndex: root.cursorIndex === index
                  ? root.expandedControlCursorIndex : -1
                onExpandedControlCountChanged: {
                  if (index === root.cursorIndex && root.expandedControlCursorIndex >= expandedControlCount)
                    root.expandedControlCursorIndex = expandedControlCount - 1
                }
                // Keep the cursor on the open selector even when another
                // mode appears or disappears earlier in the same row.
                readonly property int openControlIndex: climate
                  ? climate.activeSelectors.findIndex(selector => selector.popupOpen) : -1
                onOpenControlIndexChanged: if (openControlIndex >= 0) cursorRequested(openControlIndex)
                onCursorRequested: function(controlIndex) {
                  root.cursorActive = true
                  root.cursorIndex = index
                  root.expandedControlCursorIndex = controlIndex
                }
                onExpandToggled: {
                  root.toggleRowExpansion(rowKind, entityId, roomDeviceId,
                                          expanded, roomPinned)
                }
              }
            }
          }
        }
      }
    }
  }
}
