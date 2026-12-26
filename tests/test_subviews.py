#!/usr/bin/env python3
"""Use the demo panel and actual picker to follow nested dashboard links."""

from qml_demo import run_demo
from test_panel_cursor import WINDOW

QML = """
import QtQuick
import QtTest
import Quickshell
import qs.Commons as Commons
import qs.Ui as Ui
import "plugin" as HA
import "plugin/ConfigStore.js" as Config

ShellRoot {
  id: test
  property int step: 0
  readonly property string thermostat: "climate.living_room_thermostat"
  readonly property string helper: "input_boolean.kitchen_guest_mode"
  readonly property string reading: "sensor.kitchen_temperature"
  readonly property string lamp: "light.living_room_lamp"
  readonly property var ordered: [thermostat, reading, helper]
  readonly property var source: Config.dashboardViews("rooms", [
    { path: "home", title: "Home", entityIds: [lamp, reading], sections: [
      { title: "Lights", entityIds: [lamp] },
      { title: "Heating", entityIds: [reading], links: [{ path: "heat", title: "Radiators" }] }
    ]},
    { path: "options", subview: true, title: "Room options", entityIds: [helper],
      links: [{path:"heat", title:"Radiators", sourceIds:[helper]}] },
    { path: "heat", subview: true, title: "Climate", entityIds: ordered, sections: [
      { title: "Climate", entityIds: ordered, links: [
        { path: "options", title: "Room options", entityId: thermostat, sourceIds: [helper] }
      ] }
    ]}
  ])
  property string favorites
  HA.Service { id: hass }
  function serviceFor(plugin) { return hass }
  Ui.PluginBarApi { id: api; pluginId: "hass"; moduleName: "hass"; shell: test }
  Commons.Translations { id: strings; directory: Qt.resolvedUrl("plugin/i18n") }
  TestEvent { id: events }
  FloatingWindow {
    implicitWidth: 420
    implicitHeight: 640
    HA.Panel { id: panel; bar: api }
    HA.ViewImport { id: picker; service: hass; catalog: strings; width: 900; height: 500; visible: false }
  }
  function check(condition, message) {
    if (!condition) throw new Error(message)
  }
  function find(item, predicate) {
    if (predicate(item)) return item
    for (const child of item.children) {
      const found = find(child, predicate)
      if (found) return found
    }
    return null
  }
  function click(item) {
    test.check(item && item.visible, "missing navigation control")
    events.mouseClick(item, 10, 10, Qt.LeftButton, Qt.NoModifier, 1)
  }
  function checkShortcutSections() {
    const views = Config.dashboardViews("rooms", [
      { path: "links", title: "Shortcuts", entityIds: [], sections: [
        {title:"Room", entityIds:[], links:[{path:"a",title:"View A"}]},
        {title:"Room", entityIds:[], links:[{path:"b",title:"View B"}]}
      ] },
      { path:"a", title:"View A", subview:true, entityIds:[test.lamp] },
      { path:"b", title:"View B", subview:true, entityIds:[test.helper] }
    ])
    const old = Config.withSubviews(views[0], views)
    test.check(hass.importView(old, [], "tabs"), "could not import a legacy shortcut list")
    picker.showViews(views)
    const group = views[0].sections[0]
    const key = picker.shortcutKey(group, 0)
    test.check(picker.previewRows.length === 2 && picker.linkCount === 2, "empty shortcut preview")
    picker.setChecked([key], false)
    test.check(picker.linkCount === 1 && picker.linked.subviews[0].path === "b",
               "shortcut-only section not skipped")
    picker.save()
    picker.showViews(views)
    test.check(picker.linkCount === 1 && picker.shortcutSkipped(group, 0),
               "shortcut-only selection lost on reload")
    const reordered = Object.assign({}, views[0], {sections: views[0].sections.slice().reverse()})
    picker.showViews([reordered, views[1], views[2]])
    test.check(picker.linkCount === 1 && picker.linked.subviews[0].path === "b",
               "moving a shortcut lost its selection")
    picker.setChecked([picker.shortcutKey(reordered.sections[1], 1)], true)
    test.check(picker.linkCount === 2, "shortcut not restored")
    const mixed = Config.dashboardViews("rooms", [
      {path:"mix", title:"Mixed", entityIds:[test.lamp], sections:[
        {title:"Devices", entityIds:[test.lamp]}, group
      ]}, views[1]
    ])
    picker.showViews(mixed)
    picker.setChecked([picker.shortcutKey(group, 1)], false)
    picker.save()
    picker.showViews(mixed)
    test.check(!picker.linkCount && picker.shortcutSkipped(group, 1),
               "last explicit shortcut exclusion was lost")
  }
  function checkSharedShortcuts() {
    const link = {path:"child", title:"Shortcut"}
    const views = Config.dashboardViews("rooms", [
      { path: "shared", title: "Shared", entityIds: [test.reading], sections: [
        {title:"First", entityIds:[], links:[link]},
        {title:"Second", entityIds:[test.reading], links:[link, {path:"extra", title:"Extra"}]}
      ] },
      { path:"child", title:"Child", subview:true, entityIds:[test.lamp] },
      { path:"extra", title:"Extra", subview:true, entityIds:[test.helper] }
    ])
    picker.showViews(views)
    picker.setChecked([test.reading], false)
    test.check(picker.linkCount === 1, "skipped section still counted")
    picker.save()
    picker.showViews(views)
    test.check(picker.linkCount === 1 && picker.linked.sections.length === 1,
               "shared shortcut restored a skipped section")
  }
  function checkMissingChildren() {
    const ghost = "input_boolean.missing"
    const views = Config.dashboardViews("rooms", [
      { path: "menu", title: "Menu", entityIds: [ghost], sections: [
        { title: "Rooms", entityIds: [ghost], links: [{path:"room", title:"Room"}] }
      ] },
      { path: "room", title: "Room", subview: true, entityIds: [ghost], sections: [
        { title: "Options", entityIds: [ghost], links: [{path:"details", title:"Details"}] }
      ] },
      { path: "details", title: "Details", subview: true, entityIds: [ghost, test.reading] }
    ])
    const state = hass.states[test.reading]
    const removed = JSON.stringify({ev:"removed", generation:hass.connectionGeneration,
                                    entity_id:test.reading})
    hass.handleEvent(removed)
    picker.showViews(views)
    test.check(!picker.linkCount && !picker.canSave, "missing descendants counted as content")
    const raw = Config.withSubviews(views[0], views)
    const direct = Object.assign({}, raw, {entityIds:[], sections:[], links:raw.sections[0].links})
    test.check(!hass.importView(direct, [], "sections"),
               "service accepted a menu with no usable descendants")
    hass.applyStateChanged(state)
    test.check(picker.linkCount === 2 && picker.canSave, "live grandchild lost its menu")
    picker.setChecked([ghost], false)
    test.check(!picker.linkCount && !picker.canSave, "explicitly skipped section kept its menu")
    test.check(picker.sectionSkipped([ghost]), "cannot undo a skip for absent devices")
    picker.setChecked([ghost], true)
    test.check(picker.linkCount === 2 && !picker.selected.length, "absent section not restored")
    picker.save()
    const children = hass.activeView.subviews
    test.check(!children[0].entityIds.length && children[1].entityIds.join() === test.reading,
               "a missing entity entered a linked page")
    hass.applyStateChanged({entity_id:ghost, state:"off", attributes:{}})
    test.check(!picker.selected.length && picker.linkCount === 2,
               "a returning unchecked entity hid an imported shortcut")
    hass.handleEvent(JSON.stringify({ev:"removed", generation:hass.connectionGeneration,
                                     entity_id:ghost}))
    hass.handleEvent(removed)
    picker.showViews(views)
    test.check(picker.linkCount === 2 && picker.canSave, "saved descendant lost on reload")
    picker.save()
    test.check(hass.activeView.subviews[1].entityIds.join() === test.reading,
               "saved descendant lost on update")
    const other = Object.assign({}, views[0], {path:"other"})
    const moved = Object.assign({}, views[1], {entityIds:[test.reading]})
    picker.showViews(Config.dashboardViews("rooms", [other, views[1], views[2]]))
    test.check(!picker.canSave, "another import inherited a missing entity")
    picker.showViews(Config.dashboardViews("rooms", [views[0], moved]))
    test.check(!picker.canSave, "another page inherited a missing entity")
    hass.applyStateChanged(state)
  }
  Timer {
    running: true
    repeat: true
    interval: 100
    onTriggered: {
      if (!hass.connected || picker.pending) return
      try {
        if (test.step === 0) {
          test.favorites = JSON.stringify(hass.favorites)
          picker.showViews(test.source)
          test.check(picker.linkCount === 2 && picker.includeSubviews, "linked preview")
          picker.setChecked([test.reading], false)
          test.check(picker.linkCount === 0, "cleared section still counted")
          picker.setChecked([test.reading], true)
          picker.layoutMode = "tabs"
          picker.save()
          test.check(hass.tabs.length === 3 && !panel.pageButtons.length, "wrong section")
          test.check(!hass.openSubview("options"), "unreachable target must be rejected")
          panel.open()
          panel.selectTab(hass.tabs[2].id)
        } else if (test.step === 1) {
          test.click(test.find(panel, c => c instanceof Ui.Button && c.text === "Radiators"))
        } else if (test.step === 2) {
          test.check(panel.pageTitles[0] === "Radiators", "lost the HA button label")
          test.check(JSON.stringify(hass.entityIdsForActiveTab()) === JSON.stringify(test.ordered),
                     "dashboard entity order")
          const climate = panel.currentRow()
          test.click(test.find(climate, c => c instanceof Ui.PanelActionButton
                               && c.tooltipText === "Room options"))
        } else if (test.step === 3) {
          test.check(panel.pageTitles[1] === "Room options" && hass.rows.count === 1
                     && panel.currentRow().entityId === test.helper, "wrong room")
          events.keyClick(Qt.Key_Escape, Qt.NoModifier, 1)
        } else if (test.step === 4) {
          test.check(panel.opened && panel.pageTitles.length === 1, "escape left the panel")
          const row = panel.currentRow().parent.children[2]
          test.check(row.entityId === test.helper, "helper order")
          test.click(row)
        } else if (test.step === 5) {
          test.check(panel.pageTitles.length === 2 && !hass.pendingToggles[test.helper]
                     && hass.states[test.helper].state === "off", "navigation toggled a helper")
          // A link to an ancestor navigates back, without changing its helper.
          test.click(panel.currentRow())
          test.check(panel.pageTitles.length === 1 && !hass.pendingToggles[test.helper],
                     "link to ancestor toggled the helper")
          test.check(panel.currentRow().entityId === test.helper, "lost return position")
          panel.back()
          test.check(!panel.pageTitles.length && hass.currentTab.title === "Heating",
                     "lost parent section")
          events.keyClick(Qt.Key_O, Qt.NoModifier, 1)
        } else if (test.step === 6) {
          test.check(panel.pageTitles.length === 1, "keyboard did not open the link")
          panel.expandCursor()
        } else if (test.step === 7) {
          const controls = panel.currentRow().climate
          test.check(controls && controls.capabilities.climateTarget, "missing device control")
          controls.commitTarget(21)
        } else if (test.step === 8) {
          if (hass.states[test.thermostat].attributes.temperature !== 21) return
          panel.close()
          test.check(!panel.pageTitles.length && hass.currentTab.title === "Heating",
                     "panel reopening must start on the saved tab")
          test.check(hass.setViewLayout(hass.activeView.id, "sections"), "join sections")
          test.check(panel.pageButtons.length === 1, "inline link")
          test.check(hass.openSubview("heat"), "reopen link after layout update")
          hass.setActiveTab("favorites")
          test.check(!panel.pageTitles.length && !panel.pageButtons.length, "link leaked to favorites")
          test.check(test.favorites === JSON.stringify(hass.favorites), "favorites changed")
          picker.choose(test.source[0])
          picker.includeSubviews = false
          picker.save()
          test.check(!hass.openSubview("heat") && !hass.activeView.subviews, "opt out")
          test.checkShortcutSections()
          test.checkSharedShortcuts()
          test.checkMissingChildren()
          console.log("SUBVIEW_TEST_OK")
          Qt.quit()
        }
        test.step++
      } catch (error) {
        console.error("SUBVIEW_TEST_FAIL", test.step, error.message)
        Qt.quit()
      }
    }
  }
}
"""

if __name__ == "__main__":
    if run_demo(QML, "SUBVIEW_TEST", window=WINDOW) is not None:
        print("Subview links, original order, individual climate controls and navigation passed")
