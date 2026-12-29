Option Explicit

Dim shell, files, appPath, processEnv, codexRoot, versionFolder, candidate, newestCodex
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
Set processEnv = shell.Environment("Process")

If WScript.Arguments.Count <> 1 Then
    Err.Raise 5, "Meeting Avatar", "The desktop shortcut must specify the application path."
End If
appPath = WScript.Arguments(0)
If Not files.FileExists(appPath) Then
    Err.Raise 53, "Meeting Avatar", "The application was not found: " & appPath
End If

If Not HasCodexOnPath() Then
    codexRoot = files.BuildPath(processEnv("LOCALAPPDATA"), "OpenAI\Codex\bin")
    If files.FolderExists(codexRoot) Then
        Set newestCodex = Nothing
        FindCodex files.BuildPath(codexRoot, "codex.exe")
        For Each versionFolder In files.GetFolder(codexRoot).SubFolders
            candidate = files.BuildPath(versionFolder.Path, "codex.exe")
            FindCodex candidate
        Next
        If Not newestCodex Is Nothing Then
            processEnv("PATH") = newestCodex.ParentFolder.Path & ";" & processEnv("PATH")
        End If
    End If
End If

shell.CurrentDirectory = files.GetParentFolderName(WScript.ScriptFullName)
shell.Run Chr(34) & appPath & Chr(34), 1, False

Function HasCodexOnPath()
    Dim folder
    HasCodexOnPath = False
    For Each folder In Split(processEnv("PATH"), ";")
        folder = Replace(Trim(folder), Chr(34), "")
        If Len(folder) > 0 Then
            If files.FileExists(files.BuildPath(folder, "codex.exe")) Then
                HasCodexOnPath = True
                Exit Function
            End If
        End If
    Next
End Function

Sub FindCodex(exePath)
    Dim executable
    If Not files.FileExists(exePath) Then Exit Sub
    Set executable = files.GetFile(exePath)
    If newestCodex Is Nothing Then
        Set newestCodex = executable
    ElseIf executable.DateLastModified > newestCodex.DateLastModified Then
        Set newestCodex = executable
    End If
End Sub
