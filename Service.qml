import QtQuick
import Quickshell
import Quickshell.Io
import "Model.js" as Model

Item {
  id: root
  property string moduleName: "io.github.bmontythe3rd.smb-mapper"
  property string helperPath: Model.helperPathFromUrl(Qt.resolvedUrl("bin/smb-mapper"))
  property bool started: false
  // Set by the bar widget, which holds the plugin's settings.
  property bool notifications: true
  property var announced: ({})

  function automount() {
    if (mountProc.running)
      return
    mountProc.command = [helperPath, "automount"]
    mountProc.running = true
  }

  Component.onCompleted: startTimer.start()

  Timer {
    id: startTimer
    interval: 4000
    repeat: false
    onTriggered: root.automount()
  }

  Timer {
    interval: 30000
    running: true
    repeat: true
    onTriggered: if (root.started) root.automount()
  }

  Process {
    id: mountProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var parsed = Model.parseOutput(text)
        if (!parsed || parsed.ok !== true)
          return
        root.started = true
        var mounted = parsed.mounted || []
        var notice = Model.connectionNotice(mounted, root.announced)
        var connected = mounted.concat(parsed.skipped || [])
        for (var i = 0; i < connected.length; i++)
          root.announced[connected[i].id] = true
        if (notice && root.notifications)
          Quickshell.execDetached(["omarchy-notification-send", "-g", "󰉌", notice.title, notice.body])
      }
    }
    stderr: StdioCollector { id: mountError; waitForEnd: true }
    onExited: function(exitCode) {
      if (exitCode !== 0)
        console.warn("SMB automount failed" + (mountError.text ? ": " + mountError.text : ""))
    }
  }
}
