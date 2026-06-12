# Convenience launcher: run the ASCII movie player using the project venv.
# Usage: .\play.ps1 MOVIE.mp4 [options]   or   .\play.ps1 https://youtu.be/... [options]
& "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\asciimovie.py" @args
