' PC Pocket launcher. Starts start_agent.pyw with the venv pythonw.exe and no window.
Option Explicit

Dim shell, fso, root, pythonw, script
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

root = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = root & "\.venv\Scripts\pythonw.exe"
script = root & "\start_agent.pyw"

If Not fso.FileExists(pythonw) Then
  MsgBox "PC Pocket is not installed yet." & vbCrLf & vbCrLf & _
         "Run install.ps1 first.", vbExclamation, "PC Pocket"
  WScript.Quit 1
End If

shell.CurrentDirectory = root
' 0 = hidden window, False = do not wait for it to finish.
shell.Run """" & pythonw & """ """ & script & """", 0, False
