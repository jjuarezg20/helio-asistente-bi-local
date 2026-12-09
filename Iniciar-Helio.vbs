Option Explicit
Dim shell, fso, base, python, command
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
python = base & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(python) Then
    MsgBox "Primero ejecute Instalar-Helio.cmd en esta carpeta.", vbInformation, "Helio"
    WScript.Quit 1
End If
shell.CurrentDirectory = base
command = Chr(34) & python & Chr(34) & " -m helio"
shell.Run command, 0, False
