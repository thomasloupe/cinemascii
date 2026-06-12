@echo off
rem Convenience launcher: run the ASCII movie player using the project venv.
rem Usage: play MOVIE.mp4 [options]   or   play https://youtu.be/... [options]
"%~dp0.venv\Scripts\python.exe" "%~dp0asciimovie.py" %*
