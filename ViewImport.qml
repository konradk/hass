pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "ConfigStore.js" as ConfigStore

// This component exists only while Views is open. Dashboard previews and
// selection drafts disappear when it closes. Only Save changes the panel.
Item {
  id: picker
  required property var service
  required property var catalog
  readonly property color fg: Commons.Color.menu.text
  readonly property color dim: Qt.darker(fg, 1.35)
  readonly property string family: Style.font.menuFamily
  readonly property var saved: service.importedViews

  property var dashboards: []
  property int dashboardIndex: -1
  property var views: []
  property var view: null
  property string layoutMode: "sections"
  property bool includeSubviews: true
  // Only explicit choices belong to the draft. A reload can temporarily
  // omit a row without changing the user's choice for that entity.
  property var choices: Object.create(null)
  property int pending: 0
  property var reloadTarget: null
  property bool autoPick: false
  property bool managing: false
  property var removal: null
  readonly property bool confirming: !!removal && removal.scope === service.viewScope
    && !!view && removal.id === view.id
  property string notice: ""
  readonly property var existing: view ? saved.find(function(v) { return v.id === picker.view.id }) : null
  readonly property var ids: view ? view.entityIds : []
  // Shortcut-only sections have no row IDs to select. Their draft keys
  // cannot collide with entity IDs, and never enter the saved entity list.
  readonly property var restored: view && existing
    ? ConfigStore.restoredShortcuts(view.sections, existing.sections) : new Set()

  function shortcutKey(group, index) {
    const key = ConfigStore.shortcutSignature(group)
    let occurrence = 0
    for (let i = 0; view && i < index && i < view.sections.length; i++) {
      const earlier = view.sections[i]
      if (!earlier.entityIds.length && ConfigStore.shortcutSignature(earlier) === key) occurrence++
    }
    return "@" + key + occurrence
  }

  function shortcutSkipped(group, index) {
    const checked = choices[shortcutKey(group, index)]
    if (checked !== undefined) return !checked
    return !!existing && (!!existing.subviews || existing.skipShortcuts === true)
      && !restored.has(index)
  }

  readonly property var draft: {
    if (!view || managing) return view
    const page = service.importablePage(view, existing, choices, restored)
    const groups = page.sections.filter(function(section, i) {
      const original = picker.view.sections[i]
      return original.entityIds.length || !picker.shortcutSkipped(original, i)
    })
    return Object.assign({}, page, {sections: groups})
  }

  readonly property var previewRows: {
    if (!view) return []
    const result = []
    const groups = view.sections.length ? view.sections : [view]
    groups.forEach(function(group, index) {
      const title = group === picker.view ? "" : group.title
      if (!group.entityIds.length && group.links) {
        result.push({entityId: "", heading: title, shortcut: group, groupIndex: index,
                     members: [picker.shortcutKey(group, index)]})
      }
      group.entityIds.forEach(function(id, i) {
        result.push({entityId: id, heading: i === 0 ? title : "",
                     members: i === 0 ? group.entityIds : []})
      })
    })
    return result
  }
  readonly property var childPages: !view || managing ? [] : service.importableSubviews(views, existing)
  readonly property var linked: !view || managing ? null
    : ConfigStore.withSubviews(Object.assign({}, draft, {entityIds: selected}), childPages)
  readonly property int linkCount: linked && linked.subviews ? linked.subviews.length : 0
  readonly property var excluded: {
    const skip = Object.create(null)
    const prior = existing && !managing ? new Set(existing.entityIds) : null
    ids.forEach(function(id) {
      const checked = picker.choices[id]
      if (checked === false || (checked === undefined && prior && !prior.has(id)))
        skip[id] = true
    })
    return skip
  }
  readonly property var selected: draft ? draft.entityIds.filter(function(id) {
    return !picker.excluded[id]
  }) : []
  readonly property bool tooMany: selected.length > ConfigStore.MAX_VIEW_ITEMS
  readonly property bool full: !existing && saved.length >= ConfigStore.MAX_VIEWS
  readonly property bool canSave: managing
    ? !!existing && layoutMode !== existing.layout
    : service.connected && (selected.length > 0 || (includeSubviews && linkCount > 0))
      && !tooMany && !full

  function choose(candidate) {
    notice = ""
    removal = null
    view = candidate || null
    layoutMode = existing ? existing.layout : "sections"
    includeSubviews = !existing || !!existing.subviews || existing.skipShortcuts === true
    choices = Object.create(null)
    preview.positionViewAtBeginning()
    if (view) Qt.callLater(revealChoice)
  }

  function revealChoice() {
    if (!view) return
    var index = views.findIndex(function(v) { return v.id === picker.view.id })
    if (index >= 0) viewList.positionViewAtIndex(index, ListView.Contain)
  }

  function showViews(items) {
    views = items
    var active = reloadTarget || service.activeView
    choose((active && items.find(function(v) { return v.id === active.id })) || items[0])
    if (!view) return
    if (reloadTarget && view.id === reloadTarget.id) {
      layoutMode = reloadTarget.layout
      includeSubviews = reloadTarget.includeSubviews
      choices = reloadTarget.choices
    }
    reloadTarget = null
  }

  function request(path) {
    pending = service.requestDashboard(path)
    if (!pending) notice = "views.error"
    else timeout.restart()
  }

  function resetSource() {
    pending = 0
    timeout.stop()
    dashboards = []
    dashboardIndex = -1
    managing = false
    showViews([])
  }

  function reload(newSession) {
    // Neither request in a refresh has a visible view until it succeeds.
    // Keep the original draft across retries, even if the dashboard list failed.
    if (newSession) reloadTarget = null
    else if (view || !reloadTarget) {
      const dashboard = dashboards[dashboardIndex]
      reloadTarget = dashboard || managing ? {
        urlPath: dashboard ? dashboard.urlPath : null, id: view ? view.id : "",
        layout: layoutMode, choices: choices, includeSubviews: includeSubviews
      } : null
    }
    resetSource()
    if (service.connected) request()
    else notice = "views.offline"
  }

  function selectDashboard(index, automatic) {
    pending = 0
    timeout.stop()
    dashboardIndex = index
    autoPick = automatic
    managing = index < 0
    if (managing) showViews(saved)
    else {
      showViews([])
      request(dashboards[index].urlPath)
    }
  }

  function receive(event) {
    if (!pending || event.requestId !== pending) return
    pending = 0
    timeout.stop()
    if (event.error) {
      notice = "views.error"
      return
    }
    if (event.ev === "dashboards") {
      dashboards = ConfigStore.dashboardList(event.dashboards)
      if (!dashboards.length) { notice = "views.empty"; return }
      if (reloadTarget && reloadTarget.urlPath === null && saved.length) {
        selectDashboard(-1, false)
        return
      }
      const previous = reloadTarget || service.activeView || saved[0]
      const preferred = previous ? dashboards.findIndex(function(d) {
        return d.urlPath === previous.urlPath
      }) : -1
      selectDashboard(Math.max(0, preferred), preferred < 0)
      return
    }
    if (dashboardIndex < 0 || event.urlPath !== dashboards[dashboardIndex].urlPath) return
    var items = ConfigStore.dashboardViews(event.urlPath, event.views)
    // The automatic Overview and Map often have no Lovelace views.
    // Follow at most two alternatives, only on the initial open.
    if (!items.length && autoPick && dashboardIndex < 2 && dashboardIndex + 1 < dashboards.length) {
      selectDashboard(dashboardIndex + 1, true)
      return
    }
    showViews(items)
    if (!items.length) notice = "views.empty"
  }

  function sectionSkipped(members) {
    return members.some(function(id) {
      if (picker.choices[id] === false) return true
      if (!picker.excluded[id]) return false
      return picker.service.canImportEntity(id, picker.existing) || (picker.draft
        && picker.draft.sections.some(function(group) { return group.entityIds.includes(id) }))
    })
  }

  function setChecked(members, checked) {
    const next = Object.assign(Object.create(null), choices)
    members.forEach(function(id) { next[id] = checked })
    choices = next
    notice = ""
    removal = null
  }

  function save() {
    if (!canSave) return
    removal = null
    // Distinguish skipping the last shortcut section from opting out of
    // subviews entirely. Only the former needs a saved exclusion.
    let candidate = includeSubviews && linked ? linked : draft
    if (!managing && !linkCount && draft.sections.length < view.sections.length)
      candidate = Object.assign({}, candidate, {skipShortcuts: true})
    const success = managing ? service.setViewLayout(view.id, layoutMode)
      : service.importView(candidate, selected, layoutMode)
    if (!success) {
      notice = "views.failed"
      return
    }
    if (managing) showViews(saved)
    else choices = Object.create(null)
    notice = "views.success"
  }

  function remove() {
    if (!existing) return
    if (!confirming) {
      removal = { id: view.id, scope: service.viewScope }
      return
    }
    const target = removal
    removal = null
    if (!service.removeView(target.id, target.scope)) {
      notice = "views.failed"
      return
    }
    if (managing && !saved.length) { reload(); return }
    if (managing) showViews(saved)
    else choose(view)
    notice = "views.removed"
  }

  Component.onCompleted: reload()
  Connections {
    target: picker.service
    function onViewScopeChanged() {
      // Offline server changes do not emit connectedChanged. Drop old
      // previews and confirmations before accepting work for the new server.
      picker.reloadTarget = null
      picker.resetSource()
      if (!picker.service.connected) picker.notice = "views.offline"
    }
    function onConnectedChanged() { picker.reload(true) }
    function onDashboardReceived(response) { picker.receive(response) }
  }
  Timer {
    id: timeout
    interval: 12000
    onTriggered: { picker.pending = 0; picker.notice = "views.error" }
  }

  component LabelText: Text {
    textFormat: Text.PlainText
    font.family: Style.font.menuFamily
    font.pixelSize: Style.font.bodySmall
    color: Commons.Color.menu.text
    elide: Text.ElideRight
  }

  component Action: Button {
    fontFamily: Style.font.menuFamily
    foreground: Commons.Color.menu.text
    fontSize: Style.font.bodySmall
    focusable: true
    bordered: true
    opacity: enabled ? 1 : 0.45
  }

  Item {
    id: source
    anchors { top: parent.top; left: parent.left; right: parent.right }
    height: Math.max(dropdown.implicitHeight, refresh.implicitHeight)
    LabelText {
      id: dashboardLabel
      anchors.verticalCenter: parent.verticalCenter
      text: picker.catalog.t("views.source")
      color: picker.dim
    }
    Dropdown {
      id: dropdown
      anchors { left: dashboardLabel.right; leftMargin: Style.spacing.lg; verticalCenter: parent.verticalCenter }
      width: Math.max(Style.space(70), Math.min(Style.space(320),
        parent.width - x - refresh.width - (layoutChoice.visible ? layoutChoice.width : 0) - Style.spacing.huge))
      showLabel: false
      fontFamily: picker.family
      foreground: picker.fg
      options: {
        var items = picker.dashboards.map(function(d, index) {
          return { value: String(index), label: d.title }
        })
        if (picker.saved.length) items.push({ value: "-1",
          label: picker.catalog.t("views.saved").arg(Commons.I18n.formatNumber(picker.saved.length)) })
        return items
      }
      // Dropdown writes value itself when the user chooses an option.
      Binding on value {
        value: picker.dashboardIndex >= 0 || picker.managing ? String(picker.dashboardIndex) : ""
      }
      onChanged: function(value) {
        picker.reloadTarget = null
        picker.selectDashboard(Number(value), false)
      }
    }
    Action {
      id: refresh
      anchors { left: dropdown.right; leftMargin: Style.spacing.md; verticalCenter: parent.verticalCenter }
      text: picker.catalog.t("views.reload")
      enabled: picker.service.connected && !picker.pending
      onClicked: picker.reload()
    }
    ButtonGroup {
      id: layoutChoice
      anchors { right: parent.right; verticalCenter: parent.verticalCenter }
      visible: !!picker.view && picker.view.sections.length > 1
      foreground: picker.fg
      fontFamily: picker.family
      fontSize: Style.font.bodySmall
      options: [{ value: "sections", label: picker.catalog.t("views.together") },
                { value: "tabs", label: picker.catalog.t("views.split") }]
      value: picker.layoutMode
      onChanged: function(value) {
        picker.layoutMode = value
        picker.notice = ""
        picker.removal = null
      }
    }
  }

  Item {
    id: body
    anchors { top: source.bottom; bottom: rule.top; left: parent.left; right: parent.right }
    anchors.topMargin: Style.spacing.xxl
    anchors.bottomMargin: Style.spacing.lg

    Item {
      id: leftPane
      anchors { top: parent.top; bottom: parent.bottom; left: parent.left }
      width: Math.floor(parent.width * 0.365)
      PanelSectionHeader {
        y: (entityHeader.height - implicitHeight) / 2
        text: picker.catalog.t("views.title")
        foreground: picker.fg
        fontFamily: picker.family
      }
      ListView {
        id: viewList
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; top: parent.top }
        anchors.topMargin: entityHeader.height + Style.spacing.md
        clip: true
        model: picker.views
        spacing: Style.spacing.xxs
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        delegate: CursorSurface {
          id: choice
          required property var modelData
          width: viewList.width
          implicitHeight: labels.implicitHeight + Style.spacing.lg * 2
          current: !!picker.view && picker.view.id === modelData.id
          hasCursor: hover.hovered
          foreground: picker.fg
          HoverHandler { id: hover }
          Column {
            id: labels
            anchors { verticalCenter: parent.verticalCenter; left: parent.left; right: mark.left }
            anchors.leftMargin: Style.spacing.xl
            spacing: Style.spacing.xxs
            LabelText {
              width: parent.width
              text: choice.modelData.title
              font.bold: choice.current
            }
            LabelText {
              width: parent.width
              text: {
                var count = choice.modelData.entityIds.length
                var summary = picker.catalog.tn("views.count", count).arg(Commons.I18n.formatNumber(count))
                return choice.modelData.subview ? picker.catalog.t("views.subview") + " · " + summary : summary
              }
              color: picker.dim
              font.pixelSize: Style.font.caption
            }
          }
          LabelText {
            id: mark
            anchors { verticalCenter: parent.verticalCenter; right: parent.right; rightMargin: Style.spacing.xl }
            text: picker.saved.some(function(v) { return v.id === choice.modelData.id }) ? "✓" : ""
            color: Commons.Color.accent
          }
          MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: picker.choose(choice.modelData)
          }
        }
      }
    }

    Item {
      id: rightPane
      anchors { top: parent.top; bottom: parent.bottom; left: leftPane.right; right: parent.right }
      anchors.leftMargin: Style.spacing.huge
      Item {
        id: entityHeader
        anchors { top: parent.top; left: parent.left; right: parent.right }
        height: Style.spacing.controlHeight
        PanelSectionHeader {
          anchors { left: parent.left; right: checks.left; verticalCenter: parent.verticalCenter }
          elide: Text.ElideRight
          text: picker.catalog.t("views.selection")
            .arg(Commons.I18n.formatNumber(picker.selected.length))
            .arg(Commons.I18n.formatNumber(picker.ids.length))
          foreground: picker.fg
          fontFamily: picker.family
        }
        Row {
          id: checks
          anchors { right: parent.right; verticalCenter: parent.verticalCenter }
          spacing: Style.spacing.md
          visible: !picker.managing && picker.ids.length > 0
          Action {
            text: picker.catalog.t("views.all")
            onClicked: picker.setChecked(picker.ids, true)
          }
          Action {
            text: picker.catalog.t("views.none")
            onClicked: picker.setChecked(picker.ids, false)
          }
        }
      }
      Toggle {
        id: subviewChoice
        anchors { left: parent.left; right: parent.right; top: entityHeader.bottom }
        visible: picker.linkCount > 0
        height: visible ? implicitHeight : 0
        fontFamily: picker.family
        foreground: picker.fg
        titleSize: Style.font.bodySmall
        label: picker.catalog.t("views.includeSubviews").arg(Commons.I18n.formatNumber(picker.linkCount))
        checked: picker.includeSubviews
        onClicked: {
          picker.includeSubviews = !picker.includeSubviews
          picker.notice = ""
          picker.removal = null
        }
      }
      LabelText {
        anchors { left: parent.left; right: parent.right; top: subviewChoice.bottom; topMargin: Style.spacing.xl }
        visible: !!picker.view && !picker.previewRows.length && !picker.linkCount && !picker.view.subviews
        text: picker.catalog.t("views.noEntities")
        wrapMode: Text.WordWrap
        color: picker.dim
      }
      ListView {
        id: preview
        anchors { left: parent.left; right: parent.right; top: subviewChoice.bottom; bottom: parent.bottom }
        anchors.topMargin: Style.spacing.md
        clip: true
        spacing: Style.spacing.xxs
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        model: picker.previewRows
        delegate: Column {
          id: entry
          required property var modelData
          readonly property string entityId: modelData.entityId
          readonly property bool shortcut: !!modelData.shortcut
          readonly property bool available: !!picker.service.states[entityId]
          readonly property bool selectable: picker.service.canImportEntity(entityId, picker.existing)
          readonly property bool checked: selectable && !picker.excluded[entityId]
          width: preview.width
          Item {
            visible: entry.modelData.heading !== ""
            width: parent.width
            height: visible ? Style.spacing.controlHeight : 0
            PanelSectionHeader {
              anchors { left: parent.left; right: groupChoice.left; verticalCenter: parent.verticalCenter }
              text: entry.modelData.heading.toUpperCase()
              elide: Text.ElideRight
              foreground: picker.fg
              fontFamily: picker.family
            }
            Button {
              id: groupChoice
              anchors { right: parent.right; verticalCenter: parent.verticalCenter }
              visible: !picker.managing && picker.view && (picker.view.sections.length > 1 || entry.shortcut)
              readonly property bool anySkipped: entry.shortcut
                ? picker.shortcutSkipped(entry.modelData.shortcut, entry.modelData.groupIndex)
                : picker.sectionSkipped(entry.modelData.members)
              text: picker.catalog.t(anySkipped ? "views.addSection" : "views.skipSection")
              fontFamily: picker.family
              fontSize: Style.font.caption
              foreground: picker.dim
              onClicked: picker.setChecked(entry.modelData.members, anySkipped)
            }
          }
          LabelText {
            visible: entry.shortcut
            width: parent.width
            text: entry.shortcut ? entry.modelData.shortcut.links.map(link => link.title).join(" · ") : ""
            opacity: groupChoice.anySkipped ? 0.5 : 1
            color: picker.dim
          }
          CursorSurface {
            visible: !entry.shortcut
            width: parent.width
            implicitHeight: description.implicitHeight + Style.spacing.md * 2
            hasCursor: rowHover.hovered && enabled
            enabled: entry.selectable && !picker.managing
            opacity: entry.available ? 1 : 0.65
            HoverHandler { id: rowHover }
            LabelText {
              id: check
              anchors { left: parent.left; leftMargin: Style.spacing.lg; verticalCenter: parent.verticalCenter }
              width: Style.space(24)
              font.pixelSize: Style.font.heading
              text: entry.checked ? "󰄲" : "󰄱"
              color: entry.checked ? Commons.Color.accent : picker.dim
            }
            Column {
              id: description
              anchors { left: check.right; right: parent.right; verticalCenter: parent.verticalCenter }
              anchors.rightMargin: Style.spacing.lg
              spacing: Style.spacing.xxs
              LabelText {
                width: parent.width
                text: entry.shortcut ? "" : picker.service.displayName(entry.entityId)
              }
              LabelText {
                width: parent.width
                font.pixelSize: Style.font.caption
                text: entry.available ? entry.entityId : picker.catalog.t("views.missing")
                color: picker.dim
              }
            }
            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: picker.setChecked([entry.entityId], !entry.checked)
            }
          }
        }
      }
    }
  }

  PanelSeparator {
    id: rule
    anchors { left: parent.left; right: parent.right; bottom: footer.top }
    anchors.bottomMargin: Style.spacing.lg
  }
  Item {
    id: footer
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
    height: Math.max(message.implicitHeight, buttons.implicitHeight)
    LabelText {
      id: message
      anchors { verticalCenter: parent.verticalCenter; left: parent.left; right: buttons.left }
      anchors.rightMargin: Style.spacing.lg
      color: picker.notice === "views.success" ? Commons.Color.accent : picker.fg
      wrapMode: Text.WordWrap
      text: {
        if (picker.pending) return picker.catalog.t("views.loading")
        if (picker.confirming) return picker.catalog.t("views.removing")
        if (picker.service.configWriteFailed) return picker.catalog.t("views.failed")
        if (picker.notice) return picker.catalog.t(picker.notice)
        if (picker.tooMany) return picker.catalog.t("views.limit").arg(Commons.I18n.formatNumber(ConfigStore.MAX_VIEW_ITEMS))
        if (picker.full) return picker.catalog.t("views.full").arg(Commons.I18n.formatNumber(ConfigStore.MAX_VIEWS))
        if (picker.managing) return picker.catalog.t("views.savedHint")
        return picker.catalog.t(picker.existing ? "views.existing" : "views.hint")
      }
    }
    Row {
      id: buttons
      anchors { right: parent.right; verticalCenter: parent.verticalCenter }
      spacing: Style.spacing.lg
      Action {
        visible: !!picker.existing
        text: picker.catalog.t(picker.confirming ? "views.confirm" : "views.remove")
        foreground: picker.confirming ? Commons.Color.urgent : picker.fg
        onClicked: picker.remove()
      }
      Action {
        visible: !picker.managing || (!!picker.view && picker.view.sections.length > 1)
        text: picker.catalog.t(picker.managing ? "views.apply" : picker.existing ? "views.update" : "views.import")
        enabled: picker.canSave
        selected: enabled
        onClicked: picker.save()
      }
    }
  }
}
