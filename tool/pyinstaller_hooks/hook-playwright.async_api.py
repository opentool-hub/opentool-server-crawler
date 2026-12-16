from PyInstaller.utils.hooks import collect_data_files


# Patchright registers a hook with the same filename. Keep this crawler bound
# to the standard Playwright package used by Crawl4AI's default browser mode.
datas = collect_data_files("playwright")
