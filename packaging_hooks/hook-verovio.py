from PyInstaller.utils.hooks import collect_data_files, collect_delvewheel_libs_directory

datas, binaries = collect_delvewheel_libs_directory("verovio")
datas += collect_data_files("verovio")
