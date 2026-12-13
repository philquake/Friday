' Double-click to open Friday with no console window.
Set fso = CreateObject("Scripting.FileSystemObject")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
' Full path: cmd does not always search the current folder for a bare file name.
CreateObject("WScript.Shell").Run "cmd /c """ & folder & "\friday.cmd""", 0, False
