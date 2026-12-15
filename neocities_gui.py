import configparser, flet, hashlib, os

from neocities_api import list_files as neocities_api_list, info as neocities_api_info, download_file as neocities_download_file, NeocitiesDirectory, NeocitiesDirectoryEntry, NeocitiesDirectoryContent, FilesWithHash, files_need_upload_check as neocities_check_files_uploaded, upload_files as neocities_upload_files, NEOCITIES_LIST_ROOT

from functools import partial
from itertools import batched

from dataclasses import dataclass, field

from abc import ABC, abstractmethod
from collections.abc import Callable

from enum import Enum

GUI_WIDTH = 600
GUI_HEIGHT = 400

GUI_PAGE_HEIGHT = 220

GUI_TITLE = "Neocities GUI"

SETTINGS_ICON = flet.Icons.SETTINGS

BACK_ARROW_ICON = flet.Icons.ARROW_BACK
FORWARD_ARROW_ICON = flet.Icons.ARROW_FORWARD

DIRECTORY_ICON_DOWNLOAD = flet.Icons.FOLDER
DIRECTORY_ICON_NO_DOWNLOAD = flet.Icons.FOLDER_OUTLINED

FILE_ICON_DOWNLOAD = flet.Icons.INSERT_DRIVE_FILE
FILE_ICON_NO_DOWNLOAD = flet.Icons.INSERT_DRIVE_FILE_OUTLINED

FILE_ICON_UPLOAD = flet.Icons.UPLOAD_FILE
FILE_ICON_NO_UPLOAD = flet.Icons.INSERT_DRIVE_FILE_OUTLINED

UPLOAD_REFRESH_ICON = flet.Icons.REFRESH

SETTINGS_FILE = "settings.ini"

SETTINGS_FILE_DEFAULT = "DEFAULT"

SETTINGS_FILE_API_KEY = "API_KEY"
SETTINGS_FILE_SITE_DIRECTORY = "SITE_DIRECTORY"

FILE_LIST_PAGE_NUM_ITEMS = 5

DOWNLOAD_BUTTONS_SELECT_ALL_VISIBLE_OFFSET = flet.Offset(x = 0.3575, y = 0)
DOWNLOAD_BUTTONS_DESELECT_ALL_VISIBLE_OFFSET = flet.Offset(x = 0.30125, y = 0)

DOWNLOAD_BUTTONS_NO_TEXT_VISIBLE_OFFSET = flet.Offset(x = 0.7785, y = 0)

SETTINGS_OFFSET = flet.Offset(x = 0.96, y = 0)

UPLOAD_OFFSET = flet.Offset(x = 0.4725, y = 0)

SELECT_ALL_BUTTON_TEXT = "Select All"
DESELECT_ALL_BUTTON_TEXT = "Deselect All"

DISPLAY_COLUMN_HEIGHT = 250

COLLECTING_FILES = "Collecting file information for download.."
UPLOADING_FILES = "Collecting file information for upload.."

# API usage involving sets of files is batched
NEOCITIES_API_REQUEST_BATCH_SIZE = 50

# Neocities file uploading via API has a 100 MB limit: https://neocities.org/api#upload
FILE_BATCH_SIZE_MB = 100

type PageNameControl = flet.TextButton | flet.Text

download_tab = flet.Tab(label = "Download")
upload_tab = flet.Tab(label = "Upload")

tab_bar = flet.TabBar(tabs = [download_tab, upload_tab])

tabs = flet.Tabs(
    content = flet.Row(controls = [tab_bar]),
    length = 2
)

display_column = flet.Column(width = GUI_WIDTH, height = DISPLAY_COLUMN_HEIGHT)

download_display_text = flet.Text()
download_display_progress_bar = flet.ProgressBar(width = GUI_WIDTH)

upload_display_text = flet.Text()
upload_display_progress_bar = flet.ProgressBar(width = GUI_WIDTH)

download_display_progress_text = flet.Text(value = COLLECTING_FILES)
upload_display_progress_text = flet.Text(value = UPLOADING_FILES)

download_button = flet.TextButton(visible = False)
upload_button = flet.TextButton(visible = False)

next_page_button = flet.IconButton(icon = FORWARD_ARROW_ICON, visible = False)
previous_page_button = flet.IconButton(icon = BACK_ARROW_ICON, visible = False)

settings_button = flet.IconButton(icon = SETTINGS_ICON)
settings_site_directory_button = flet.IconButton(icon = DIRECTORY_ICON_DOWNLOAD, align = flet.Alignment.CENTER)

toggle_all_none_button = flet.TextButton(visible = False)

refresh_uploads_button = flet.IconButton(icon = UPLOAD_REFRESH_ICON, visible = False)

settings_api_key = flet.TextField(width = 400, height = 50, margin = flet.Margin(left = 80, top = 30), label = "API Key")
settings_api_key.error_style = flet.TextStyle(height = 1.05)

settings_site_directory = flet.TextField(width = 375, height = 50, margin = flet.Margin(left = 80, top = 30), label = "Site directory", read_only = True)
settings_site_directory_row = flet.Row(controls = [settings_site_directory, settings_site_directory_button])

download_buttons_row_controls = [toggle_all_none_button, download_button, previous_page_button, next_page_button, settings_button]
upload_buttons_row_controls: list[flet.Control] = [refresh_uploads_button, upload_button, previous_page_button, next_page_button, settings_button]

buttons_row = flet.Row(controls = [], width = GUI_WIDTH, height = 25)

site_download_directory_entries: dict[NeocitiesDirectory, DownloadDirectoryEntries] = {}
site_upload_directory_entries: dict[NeocitiesDirectory, UploadDirectoryEntries] = {}

def is_file_already_added(file_path: str):
    for (download_directory, download_directory_entry) in site_download_directory_entries.items():
        for download_directory_file in download_directory_entry.files:
            if download_directory_file.directory_path() == file_path:
                return True
                
    return False
    
def make_clickable_directory_name(directory_name_text: str, directory_type: DirectoryType, parent_directory: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str) -> flet.TextButton:
    clickable_directory_button = flet.TextButton(directory_name_text)
    
    if directory_type == DirectoryType.DOWNLOAD:
        clickable_directory_button.on_click = partial(go_to_page_entry_site_download_directory, parent_directory, site_directory, api_key, settings_config, settings_file_path)
    elif directory_type == DirectoryType.UPLOAD:
        clickable_directory_button.on_click = partial(go_to_page_entry_site_upload_directory, parent_directory, site_directory, api_key, settings_config, settings_file_path)
        
    return clickable_directory_button
    
def make_unclickable_directory_button(directory_name_text: str):
    return flet.Text(directory_name_text)
    
def find_parent_directory(neocities_directory: NeocitiesDirectory, neocities_site_directories_parents: dict[str, list[NeocitiesDirectory]]) -> NeocitiesDirectory:
    directory_path_to_file = neocities_directory.path_to_file
        
    directory_last_ind_separator = neocities_directory.path_to_file.rfind("/")
    
    parent_directory_name = directory_path_to_file[directory_last_ind_separator+1:] if directory_last_ind_separator > -1 else directory_path_to_file
    
    parent_directory_path_to = directory_path_to_file[:directory_last_ind_separator] if directory_last_ind_separator > -1 else ""
                        
    maybe_matching_parent_directories = neocities_site_directories_parents.get(parent_directory_path_to, [])
    matching_parent_directories = [maybe_matching_parent_directory for maybe_matching_parent_directory in maybe_matching_parent_directories if maybe_matching_parent_directory.filename == parent_directory_name]
    
    matching_parent_directory = matching_parent_directories[0] if matching_parent_directories else ""
                
    return matching_parent_directory if matching_parent_directory else NEOCITIES_LIST_ROOT

def make_site_download_upload_displays(directory: NeocitiesDirectory, parent_directory: NeocitiesDirectory | None, directory_entries: list[NeocitiesDirectoryContent], relevant_api_key: str, site_directory: str, settings_config: configparser.ConfigParser, settings_file_path: str):
    directory_subdirectories = []
    directory_files = []
    
    for directory_entry in directory_entries:
        if isinstance(directory_entry, NeocitiesDirectory):
            directory_subdirectories.append(directory_entry)
        elif isinstance(directory_entry, NeocitiesDirectoryEntry):
            directory_files.append(directory_entry)
            
    directory_name_text = f"{directory.filename} ({relevant_api_key})"
    
    is_root_dir = directory == NEOCITIES_LIST_ROOT
    
    download_name = make_unclickable_directory_button(directory_name_text = directory_name_text) if is_root_dir else make_clickable_directory_name(directory_name_text = directory_name_text, directory_type = DirectoryType.DOWNLOAD, parent_directory = parent_directory, site_directory = site_directory, api_key = relevant_api_key, settings_config = settings_config, settings_file_path = settings_file_path)
    
    download_directory_entries = DownloadDirectoryEntries(directories = list(directory_subdirectories), files = list(directory_files), directory_name = download_name, directory = directory, parent_directory = parent_directory)
        
    for subdirectory in directory_subdirectories:
        download_directory_entries.add_directory_row(directory_to_add = subdirectory, site_directory = site_directory, api_key = relevant_api_key, settings_config = settings_config, settings_file_path = settings_file_path)
    
    for directory_file in directory_files:
        download_directory_entries.add_file_row(file = directory_file, site_directory = site_directory, api_key = relevant_api_key)
    
    site_download_directory_entries[directory] = download_directory_entries
    
    upload_name = make_unclickable_directory_button(directory_name_text = directory_name_text) if is_root_dir else make_clickable_directory_name(directory_name_text = directory_name_text, directory_type = DirectoryType.UPLOAD, parent_directory = parent_directory, site_directory = site_directory, api_key = relevant_api_key, settings_config = settings_config, settings_file_path = settings_file_path)
    
    upload_directory_entries = UploadDirectoryEntries(directories = [], files = [], directory_name = upload_name, directory = directory, parent_directory = parent_directory)
    
    site_upload_directory_entries[directory] = upload_directory_entries
        
def determine_local_files_info(site_directories: tuple[NeocitiesDirectory], site_directory: str, api_key: str) -> dict[NeocitiesDirectory, list[NeocitiesDirectoryEntry]]:
    site_directories_to_process = list(site_directories)
    
    local_files_by_site_dir = {}
    local_file_to_site_dir = {}
    
    site_dir_local_files = []
    
    if site_directory:
        while site_directories_to_process:
            neocities_directory = site_directories_to_process.pop(0)
            
            file_directory_path = neocities_directory.directory_path()
            file_directory_absolute_path = f"{site_directory}/{file_directory_path}"
            
            if os.path.exists(file_directory_absolute_path):
                local_files_in_dir = os.listdir(file_directory_absolute_path)
                local_files_site_dir_entries = []
                
                for local_file_in_dir in local_files_in_dir:
                    local_file_absolute_path = f"{file_directory_absolute_path}/{local_file_in_dir}"
                    
                    if os.path.isfile(local_file_absolute_path):
                        path_up_to_file = f"{file_directory_path}/" if file_directory_path else ""
                        
                        local_file_relative_path = f"{path_up_to_file}{local_file_in_dir}"
                        was_already_added = is_file_already_added(file_path = local_file_relative_path)
                        
                        if not was_already_added:
                            with open(local_file_absolute_path, "rb") as local_fp:
                                local_fp_digest = hashlib.file_digest(local_fp, "sha1")
                                
                                local_file_site_dir_path = f"{file_directory_path}/{local_file_in_dir}" if file_directory_path else local_file_in_dir
                                
                                local_file_sha1_hash = local_fp_digest.hexdigest()
                                
                                local_file_with_hash = FilesWithHash(file_path = local_file_site_dir_path, sha1_hash = local_file_sha1_hash)
                                
                                local_file_size = os.path.getsize(local_file_absolute_path)
                                
                                local_file_dir_entry = NeocitiesDirectoryEntry(filename = local_file_in_dir, path_to_file = file_directory_path, sha1_hash = local_file_sha1_hash, size_in_megabytes = local_file_size / 1000)
                                
                                site_dir_local_files.append(local_file_with_hash)
                                local_files_site_dir_entries.append(local_file_dir_entry)
                                
                                local_file_to_site_dir[local_file_site_dir_path] = neocities_directory
                    elif os.path.isdir(local_file_absolute_path):
                        local_dir = NeocitiesDirectory(filename = local_file_in_dir, path_to_file = neocities_directory.directory_path())
                        
                        if local_dir not in site_directories_to_process:
                            site_directories_to_process.append(local_dir)
                                
                local_files_by_site_dir[neocities_directory] = local_files_site_dir_entries
            
        for site_dir_local_file_subset in batched(site_dir_local_files, NEOCITIES_API_REQUEST_BATCH_SIZE):
            local_file_subset_upload_check = neocities_check_files_uploaded(api_key = api_key, file_paths = tuple(site_dir_local_file_subset))
                        
            for subset_upload_not_needed in local_file_subset_upload_check.upload_not_needed:
                not_needed_directory = local_file_to_site_dir[subset_upload_not_needed]
                not_needed_directory_files = local_files_by_site_dir[not_needed_directory]
                                
                local_files_by_site_dir[not_needed_directory] = [not_needed_dir_file for not_needed_dir_file in not_needed_directory_files if not_needed_dir_file.filename != subset_upload_not_needed]
    
    return local_files_by_site_dir

def make_site_download_upload_data(api_key: str, site_directory: str, settings_config: configparser.ConfigParser, settings_file_path: str):
    if site_download_directory_entries:
        site_download_directory_entries.clear()
        
    if site_upload_directory_entries:
        site_upload_directory_entries.clear()
        
    neocities_list_info = neocities_api_list(api_key = api_key)
    neocities_site_directories = neocities_list_info.site_directories
            
    neocities_site_directories_parents = neocities_list_info.site_directories_by_parent_paths
            
    for (neocities_directory, neocities_directory_files) in neocities_site_directories.items():
        parent_directory = find_parent_directory(neocities_directory = neocities_directory, neocities_site_directories_parents = neocities_site_directories_parents)
        
        make_site_download_upload_displays(directory = neocities_directory, parent_directory = parent_directory, directory_entries = neocities_directory_files, relevant_api_key = api_key, site_directory = site_directory, settings_config = settings_config, settings_file_path = settings_file_path)
        
    local_files_by_site_dir = determine_local_files_info(site_directories = tuple(neocities_site_directories.keys()), site_directory = site_directory, api_key = api_key)
    
    update_upload_entries_with_local_files(local_files_by_site_dir = local_files_by_site_dir, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path)

def go_to_settings():
    for button_row_control in buttons_row.controls:
        if button_row_control != settings_button:
            button_row_control.visible = False
            
    tab_bar.disabled = True
    tab_bar.update()
    
    buttons_row.update()

def go_from_settings(site_directory_set: bool):
    if site_download_directory_entries:
        for button_row_control in buttons_row.controls:
            if (button_row_control == download_button or button_row_control == toggle_all_none_button):
                if site_directory_set:
                    button_row_control.visible = True
            else:
                button_row_control.visible = True
                
    tab_bar.disabled = False
    tab_bar.update()
    
    buttons_row.update()

def _handle_setting_download_offset(to_settings: bool, site_directory_set: bool):
    if to_settings:
        buttons_row.offset = SETTINGS_OFFSET
    else:
        if site_directory_set:
            all_selected = all(len(downloadable_directory_entries.files) == len(downloadable_directory_entries.downloadable_files) and len(downloadable_directory_entries.directories) == len(downloadable_directory_entries.downloadable_directories) for downloadable_directory_entries in site_download_directory_entries.values())
                        
            buttons_row.offset = DOWNLOAD_BUTTONS_DESELECT_ALL_VISIBLE_OFFSET if all_selected else DOWNLOAD_BUTTONS_SELECT_ALL_VISIBLE_OFFSET
        else:
            buttons_row.offset = DOWNLOAD_BUTTONS_NO_TEXT_VISIBLE_OFFSET

def _handle_setting_upload_offset(to_settings: bool, site_directory_set: bool):
    if to_settings:
        buttons_row.offset = SETTINGS_OFFSET
    else:
        buttons_row.offset = UPLOAD_OFFSET
        
def _set_buttons_row_offset(to_settings: bool, site_directory_set: bool):
    if not site_download_directory_entries and not site_upload_directory_entries:
        buttons_row.offset = SETTINGS_OFFSET
    elif tabs.selected_index == 0: # Download
        _handle_setting_download_offset(to_settings = to_settings, site_directory_set = site_directory_set)
    elif tabs.selected_index == 1: # Upload
        _handle_setting_upload_offset(to_settings = to_settings, site_directory_set = site_directory_set)

def handle_to_settings(settings_api_key_value: str, site_directory: str, settings_file_path: str):
    display_column.controls = [settings_api_key, settings_site_directory_row]
    site_directory_set = bool(site_directory)

    if os.path.exists(settings_file_path):
        if settings_api_key_value:
            settings_api_key.value = settings_api_key_value

        if site_directory_set:
            settings_site_directory.value = site_directory

    _set_buttons_row_offset(to_settings = True, site_directory_set = site_directory_set)
    settings_button.icon = BACK_ARROW_ICON
    
    display_column.update()

def handle_from_settings(current_directory: NeocitiesDirectory, to_directory_type: DirectoryType, site_directory_set: bool, no_page_previously_displayed: bool):
    if settings_api_key.error:
        settings_api_key.error = None
        if settings_api_key.value:
            settings_api_key.value = None
        
    if to_directory_type == DirectoryType.DOWNLOAD and site_download_directory_entries:
        current_download_directory = site_download_directory_entries[current_directory]
        display_directory_page(directory_entries = current_download_directory)
        
        display_column.update()
        
        if no_page_previously_displayed:
            buttons_row.controls = download_buttons_row_controls
        
        _set_buttons_row_offset(to_settings = False, site_directory_set = site_directory_set)                
    elif to_directory_type == DirectoryType.UPLOAD and site_upload_directory_entries:
        if site_upload_directory_entries:
            current_upload_directory = site_upload_directory_entries[current_directory]
            display_directory_page(directory_entries = current_upload_directory)
            
            display_column.update()
            
        if no_page_previously_displayed:
            buttons_row.controls = upload_buttons_row_controls
        
        _set_buttons_row_offset(to_settings = False, site_directory_set = site_directory_set)
    elif not site_download_directory_entries and not site_upload_directory_entries:
        display_column.controls = []
    
    settings_button.icon = SETTINGS_ICON
    
    display_column.update()

async def settings_button_clicked(from_current_directory: NeocitiesDirectory, from_directory_type: DirectoryType, site_directory_str: str, api_key: str, settings_file_path: str, no_page_previously_displayed: bool):
    if settings_button.icon == SETTINGS_ICON:
        handle_to_settings(settings_api_key_value = api_key, site_directory = site_directory_str, settings_file_path = settings_file_path)
        go_to_settings()
    elif settings_button.icon == BACK_ARROW_ICON:
        site_directory_set = bool(site_directory_str)
                
        handle_from_settings(current_directory = from_current_directory, to_directory_type = from_directory_type, site_directory_set = site_directory_set, no_page_previously_displayed = no_page_previously_displayed)
        go_from_settings(site_directory_set = site_directory_set)
        
async def on_finished_typing_api_key(to_directory_type: DirectoryType, settings_config: configparser.ConfigParser, settings_file_path: str, no_page_previously_displayed: bool):
    settings_api_key_value = settings_api_key.value

    # Verify API key validity with the most inexpensive API call possible.
    if neocities_api_info(api_key = settings_api_key_value).ok:
        if settings_api_key.error:
            settings_api_key.error = None
            settings_api_key.update()
            
        default_config = settings_config[SETTINGS_FILE_DEFAULT]
        default_config[SETTINGS_FILE_API_KEY] = settings_api_key_value

        with open(settings_file_path, "w") as settings_file:
            settings_config.write(settings_file)

        site_directory = default_config.get(SETTINGS_FILE_SITE_DIRECTORY, "")
        site_directory_tweaked = site_directory.replace("\\", "/")
        
        make_site_download_upload_data(api_key = settings_api_key_value, site_directory = site_directory_tweaked, settings_config = settings_config, settings_file_path = settings_file_path)

        root_pages = site_download_directory_entries[NEOCITIES_LIST_ROOT].get_latest_page_view()
        set_up_navigation_buttons(page_view = root_pages)
        
        if site_directory:
            set_up_download_button(page_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = settings_api_key_value)
            
            set_download_button()
            
            set_up_upload_button(page_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = settings_api_key_value)
            
            set_upload_button()
        
        upload_button.visible = True
        refresh_uploads_button.visible = True
        
        toggle_all_none_button.visible = True
            
        update_ui_buttons(page_entry_directory = NEOCITIES_LIST_ROOT, directory_type = to_directory_type, download_directory = NEOCITIES_LIST_ROOT, upload_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = settings_api_key_value, settings_config = settings_config, settings_file_path = settings_file_path, no_page_previously_displayed = no_page_previously_displayed)

        toggle_all_none_button.content = DESELECT_ALL_BUTTON_TEXT
        
        settings_button.update()
    else:
        settings_api_key.error = "Invalid API Key"

async def handle_picking_site_directory(current_directory: NeocitiesDirectory, download_directory: NeocitiesDirectory, upload_directory: NeocitiesDirectory, to_directory_type: DirectoryType, settings_config: configparser.ConfigParser, settings_file_path: str, site_directory: str, api_key: str, no_page_previously_displayed: bool):
    site_directory = await flet.FilePicker().get_directory_path()
    if site_directory:
        settings_site_directory.value = site_directory
        
        default_settings_config = settings_config[SETTINGS_FILE_DEFAULT]
        default_settings_config[SETTINGS_FILE_SITE_DIRECTORY] = site_directory

        with open(settings_file_path, "w") as settings_file:
            settings_config.write(settings_file)
            
        make_site_download_upload_data(api_key = api_key, site_directory = site_directory, settings_config = settings_config, settings_file_path = settings_file_path)
        
        if api_key:
            root_pages = site_download_directory_entries[NEOCITIES_LIST_ROOT].get_latest_page_view()
            set_up_navigation_buttons(page_view = root_pages)
            
            set_up_download_button(page_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = api_key)
            
            set_download_button()
            
            set_up_upload_button(page_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = api_key)
            
            set_upload_button()
                
            download_button.visible = True
            toggle_all_none_button.visible = True
            
            toggle_all_none_button.content = DESELECT_ALL_BUTTON_TEXT
            
            update_ui_buttons(page_entry_directory = current_directory, directory_type = to_directory_type, download_directory = download_directory, upload_directory = upload_directory, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path, no_page_previously_displayed = no_page_previously_displayed)
            
            settings_button.update()
        
def set_up_download_display(site_directory: str, download_directory: NeocitiesDirectory, api_key: str, settings_file_path: str, to_settings: bool):
    buttons_row.controls = download_buttons_row_controls

    if site_download_directory_entries:
        if not next_page_button.visible:
            next_page_button.visible = True

        if not previous_page_button.visible:
            previous_page_button.visible = True
            
        display_pages = site_download_directory_entries[download_directory]
        display_directory_page(directory_entries = display_pages)
                
        set_up_download_button(page_directory = download_directory, site_directory = site_directory, api_key = api_key)
        
        _handle_setting_download_offset(to_settings = to_settings, site_directory_set = bool(site_directory))
        set_download_button()

def set_up_upload_display(site_directory: str, upload_directory: NeocitiesDirectory, api_key: str, settings_file_path: str, to_settings: bool):
    buttons_row.controls = upload_buttons_row_controls

    if not site_upload_directory_entries and next_page_button.visible:
        next_page_button.visible = False

    if not site_upload_directory_entries and previous_page_button.visible:
        previous_page_button.visible = False

    if site_upload_directory_entries and upload_directory:
        directory_page = site_upload_directory_entries[upload_directory]
        display_directory_page(directory_entries = directory_page)
                
        set_up_upload_button(page_directory = upload_directory, site_directory = site_directory, api_key = api_key)
    else:
        display_column.controls = []
        
    if site_upload_directory_entries:
        _handle_setting_upload_offset(to_settings = to_settings, site_directory_set = bool(site_directory))
        set_upload_button()

async def on_change_tab(e: flet.Event[flet.TabBar], settings_config: configparser.ConfigParser, download_directory: NeocitiesDirectory, upload_directory: NeocitiesDirectory, settings_file_path: str, no_page_previously_displayed: bool):
    tab_index = e.data
    
    default_settings_config = settings_config[SETTINGS_FILE_DEFAULT] if settings_config else None
    
    site_directory = default_settings_config.get(SETTINGS_FILE_SITE_DIRECTORY, "") if default_settings_config else ""
    api_key = default_settings_config.get(SETTINGS_FILE_API_KEY, "") if default_settings_config else ""

    if tab_index == 0:
        set_up_download_display(site_directory = site_directory, download_directory = download_directory, api_key = api_key, settings_file_path = settings_file_path, to_settings = False)
        
        display_column.update()
        
        buttons_row.update()
        download_button.update()
        
        update_ui_buttons(page_entry_directory = download_directory, directory_type = DirectoryType.DOWNLOAD, download_directory = download_directory, upload_directory = upload_directory, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path, no_page_previously_displayed = no_page_previously_displayed)
    elif tab_index == 1:
        set_up_upload_display(site_directory = site_directory, upload_directory = upload_directory, api_key = api_key, settings_file_path = settings_file_path, to_settings = False)
        
        display_column.update()
        
        buttons_row.update()
        upload_button.update()
        
        update_ui_buttons(page_entry_directory = upload_directory, directory_type = DirectoryType.UPLOAD, download_directory = download_directory, upload_directory = upload_directory, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path, no_page_previously_displayed = no_page_previously_displayed)
        
def display_directory_page(directory_entries: DirectoryEntries):
    entry_pages = directory_entries.get_latest_page_view()
            
    page_entry_directory_controls = [directory_entries.directory_name, entry_pages]
    display_column.controls = page_entry_directory_controls

    set_up_navigation_buttons(page_view = entry_pages)
    
def _calculate_num_files_to_download():
    num_files_to_download = 0
    for subdirectory_entries in site_download_directory_entries.values():
        num_files = len(subdirectory_entries.downloadable_files)
        num_files_to_download+=num_files

    return num_files_to_download
    
def _calculate_num_files_to_upload():
    num_files_to_upload = 0
    for subdirectory_entries in site_upload_directory_entries.values():
        num_files = len(subdirectory_entries.uploadable_files)
        num_files_to_upload+=num_files

    return num_files_to_upload
    
def set_download_button():
    num_files = _calculate_num_files_to_download()
    
    if num_files > 0 and download_button.disabled:
        download_button.disabled = False
    elif num_files == 0 and not download_button.disabled:
        download_button.disabled = True
    
    download_button.content = f"Download {num_files} files"
    
def set_upload_button():
    num_files = _calculate_num_files_to_upload()
    
    if num_files > 0 and upload_button.disabled:
        upload_button.disabled = False
    elif num_files == 0 and not upload_button.disabled:
        upload_button.disabled = True
        
    upload_button.content = f"Upload {num_files} files"
        
def on_click_toggle_all_none(e: flet.Event[flet.TextButton], current_directory: NeocitiesDirectory):
    select_all_files = e.control.content == SELECT_ALL_BUTTON_TEXT
    
    for download_directory in site_download_directory_entries.values():
        download_directory.toggle_file_selectedness(toggle_selected = select_all_files)
        
    display_directory_page(directory_entries = site_download_directory_entries[current_directory])
    
    display_column.update()
    
    if select_all_files:
        toggle_all_none_button.content = DESELECT_ALL_BUTTON_TEXT
    else:
        toggle_all_none_button.content = SELECT_ALL_BUTTON_TEXT
        
    toggle_all_none_button.update()
    
    _set_buttons_row_offset(to_settings = False, site_directory_set = True)
    buttons_row.update()
    
    set_download_button()
    download_button.update()
    
def update_ui_buttons(page_entry_directory: NeocitiesDirectory, directory_type: DirectoryType, download_directory: NeocitiesDirectory, upload_directory: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str, no_page_previously_displayed: bool):
    settings_button.on_click = partial(settings_button_clicked, page_entry_directory, directory_type, site_directory, api_key, settings_file_path, no_page_previously_displayed)
    
    settings_site_directory_button.on_click = partial(handle_picking_site_directory, page_entry_directory, download_directory, upload_directory, directory_type, settings_config, settings_file_path, site_directory, api_key, no_page_previously_displayed)
    
    tab_bar.on_click = partial(on_change_tab, settings_config = settings_config, download_directory = download_directory, upload_directory = upload_directory, settings_file_path = settings_file_path, no_page_previously_displayed = no_page_previously_displayed)
    
    settings_api_key.on_blur = partial(on_finished_typing_api_key, directory_type, settings_config, settings_file_path, no_page_previously_displayed)
    
    refresh_uploads_button.on_click = make_on_refresh_upload(page_entry_directory, site_directory, api_key, settings_config, settings_file_path)
    
def go_to_page_entry_site_download_directory(page_entry_directory: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
    directory_entries = site_download_directory_entries[page_entry_directory]
            
    display_directory_page(directory_entries = directory_entries)
    buttons_row.update()
    
    display_column.update()
    
    if site_directory:
        set_up_download_button(page_directory = page_entry_directory, site_directory = site_directory, api_key = api_key)
    
    update_ui_buttons(page_entry_directory = page_entry_directory, directory_type = DirectoryType.DOWNLOAD, download_directory = page_entry_directory, upload_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path, no_page_previously_displayed = False)
    
    toggle_all_none_button.on_click = partial(on_click_toggle_all_none, current_directory = page_entry_directory)
    
async def go_to_page_entry_site_upload_directory(page_entry_directory: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):  
    directory_entries = site_upload_directory_entries[page_entry_directory]
    
    display_directory_page(directory_entries = directory_entries)
    buttons_row.update()
    
    display_column.update()
    
    _handle_setting_upload_offset(to_settings = False, site_directory_set = bool(site_directory))
    
    set_up_upload_button(page_directory = page_entry_directory, site_directory = site_directory, api_key = api_key)
    
    update_ui_buttons(page_entry_directory = page_entry_directory, directory_type = DirectoryType.UPLOAD, download_directory = NEOCITIES_LIST_ROOT, upload_directory = page_entry_directory, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path, no_page_previously_displayed = False)

@dataclass(frozen=True)
class FileToDownload:
    path_to_file: str
    file_name: str

    file_size: int
    
@dataclass(frozen=True)
class LocalFilesInfo:
    local_files_to_upload: list[str]
    local_files_by_site_dir: dict[NeocitiesDirectory, list[NeocitiesDirectoryEntry]]
    
    local_only_dirs: list[NeocitiesDirectory]
    
class DirectoryType(Enum):
    DOWNLOAD = 1
    UPLOAD = 2
    
def _determine_default_file_icon(directory_type: DirectoryType):
    match directory_type:
        case DirectoryType.DOWNLOAD:
            return FILE_ICON_DOWNLOAD
        case DirectoryType.UPLOAD:
            return FILE_ICON_UPLOAD
            
def _determine_default_dir_icon(directory_type: DirectoryType):
    match directory_type:
        case DirectoryType.DOWNLOAD:
            return DIRECTORY_ICON_DOWNLOAD
        case DirectoryType.UPLOAD:
            return DIRECTORY_ICON_NO_DOWNLOAD
    
@dataclass
class DirectoryEntries(ABC):
    directory: NeocitiesDirectory
    parent_directory: NeocitiesDirectory | None
    
    directories: list[NeocitiesDirectory]
    files: list[NeocitiesDirectoryEntry]
    
    directory_name: PageNameControl
    
    directory_rows: dict[NeocitiesDirectory, flet.Row] = field(default_factory = dict)
    file_rows: dict[NeocitiesDirectoryEntry, flet.Row] = field(default_factory = dict)
    
    @abstractmethod
    def _directory_icon(self) -> flet.Icons:
        pass
        
    @abstractmethod
    def _file_icon(self) -> flet.Icons:
        pass
        
    @abstractmethod
    def _handle_directory_row_controls(self, icon_control: flet.IconButton, text_control: flet.TextButton, directory_to_handle: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
        pass
        
    @abstractmethod
    def _handle_directory_file_controls(self, icon_control: flet.IconButton, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        pass
    
    def _directory_entries_sort_key(self, directory_entry: NeocitiesDirectoryContent):
        return directory_entry.filename
        
    def add_directory_row(self, directory_to_add: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
        directory_icon_button = flet.IconButton(icon = self._directory_icon())
        directory_text_button = flet.TextButton(content = directory_to_add.filename)
        
        self._handle_directory_row_controls(icon_control = directory_icon_button, text_control = directory_text_button, directory_to_handle = directory_to_add, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path)
            
        directory_row = flet.Row(controls = [directory_icon_button, directory_text_button])
        
        self.directory_rows[directory_to_add] = directory_row
        
    def add_file_row(self, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        file_icon_button = flet.IconButton(icon = self._file_icon())
        file_text_button = flet.TextButton(content = file.filename)
        
        self._handle_directory_file_controls(icon_control = file_icon_button, file = file, site_directory = site_directory, api_key = api_key)
            
        file_row = flet.Row(controls = [file_icon_button, file_text_button])
        self.file_rows[file] = file_row
        
    def remove_file_row(self, file: NeocitiesDirectoryEntry):
        self.files.remove(file)
        del self.file_rows[file]
        
    def get_latest_page_view(self) -> flet.PageView:
        sorted_directories = sorted(self.directories, key = self._directory_entries_sort_key)
        
        sorted_directory_rows = [self.directory_rows[directory] for directory in sorted_directories]
        
        sorted_files = sorted(self.files, key = self._directory_entries_sort_key)
        sorted_file_rows = [self.file_rows[file] for file in sorted_files]
        
        sorted_rows = sorted_directory_rows + sorted_file_rows
        
        page_view_pages = [flet.ListView(controls = row_subset) for row_subset in batched(sorted_rows, FILE_LIST_PAGE_NUM_ITEMS)]
        
        return flet.PageView(controls = page_view_pages, height = GUI_PAGE_HEIGHT)
        
@dataclass
class DownloadDirectoryEntries(DirectoryEntries):    
    downloadable_files: list[NeocitiesDirectoryEntry] = field(default_factory=list)
    downloadable_directories: list[NeocitiesDirectory] = field(default_factory=list)
    
    def _directory_icon(self) -> flet.Icons:
        return DIRECTORY_ICON_DOWNLOAD
        
    def _file_icon(self) -> flet.Icons:
        return FILE_ICON_DOWNLOAD
        
    def add_directory_row(self, directory_to_add: NeocitiesDirectoryEntry, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
        super().add_directory_row(directory_to_add = directory_to_add, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path)
        self.downloadable_directories.append(directory_to_add)
    
    def add_file_row(self, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        super().add_file_row(file = file, site_directory = site_directory, api_key = api_key)
        self.downloadable_files.append(file)
                    
    def _handle_dir_downloadability(self, dir_to_handle: NeocitiesDirectory, site_directory: str, api_key: str):
        toggle_selected_on = dir_to_handle not in self.downloadable_directories
        
        if toggle_selected_on:
            self.downloadable_directories.append(dir_to_handle)
            self.directory_rows[dir_to_handle].controls[0].icon = DIRECTORY_ICON_DOWNLOAD
        else:
            self.downloadable_directories.remove(dir_to_handle)
            self.directory_rows[dir_to_handle].controls[0].icon = DIRECTORY_ICON_NO_DOWNLOAD
            
        directories_to_toggle = [dir_to_handle]
        
        while directories_to_toggle:
            directory_to_toggle = directories_to_toggle.pop(0)
            
            site_download_directory_entries[directory_to_toggle].toggle_file_selectedness(toggle_selected = toggle_selected_on)
            
            if site_download_directory_entries[directory_to_toggle].directories:
                directories_to_toggle.extend(site_download_directory_entries[directory_to_toggle].directories)
                
        self.directory_rows[dir_to_handle].update()
        
        set_up_download_button(page_directory = self.directory, site_directory = site_directory, api_key = api_key)
        
        set_download_button()
        download_button.update()
                        
    def _handle_file_downloadability(self, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        if file in self.downloadable_files:
            self.downloadable_files.remove(file)
            self.file_rows[file].controls[0].icon = FILE_ICON_NO_DOWNLOAD
        else:
            self.downloadable_files.append(file)
            self.file_rows[file].controls[0].icon = FILE_ICON_DOWNLOAD
            
        self.file_rows[file].update()
        
        set_up_download_button(page_directory = self.directory, site_directory = site_directory, api_key = api_key)
        
        set_download_button()
        download_button.update()
            
    def _handle_directory_row_controls(self, icon_control: flet.IconButton, text_control: flet.TextButton, directory_to_handle: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
        text_control.on_click = partial(go_to_page_entry_site_download_directory, directory_to_handle, site_directory, api_key, settings_config, settings_file_path)
             
        icon_control.on_click = partial(self._handle_dir_downloadability, directory_to_handle, site_directory, api_key)
        
    def _handle_directory_file_controls(self, icon_control: flet.IconButton, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        icon_control.on_click = partial(self._handle_file_downloadability, file, site_directory, api_key)
        
    def toggle_file_selectedness(self, toggle_selected: bool):
        for directory_row in self.directory_rows.values():
            directory_row.controls[0].icon = DIRECTORY_ICON_DOWNLOAD if toggle_selected else DIRECTORY_ICON_NO_DOWNLOAD
            
        for file_row in self.file_rows.values():
            file_row.controls[0].icon = FILE_ICON_DOWNLOAD if toggle_selected else FILE_ICON_NO_DOWNLOAD
            
        if toggle_selected:
            self.downloadable_directories = list(self.directories)
            self.downloadable_files = list(self.files)
        else:
            self.downloadable_directories = []
            self.downloadable_files = []
            
@dataclass
class UploadDirectoryEntries(DirectoryEntries):
    uploadable_files: list[NeocitiesDirectoryEntry] = field(default_factory=list)
    
    def _directory_icon(self) -> flet.Icons:
        return DIRECTORY_ICON_NO_DOWNLOAD
        
    def _file_icon(self) -> flet.Icons:
        return FILE_ICON_UPLOAD
        
    def add_file_row(self, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        super().add_file_row(file = file, site_directory = site_directory, api_key = api_key)
        self.uploadable_files.append(file)
        
    def _handle_file_uploadability(self, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        if file in self.uploadable_files:
            self.uploadable_files.remove(file)
            self.file_rows[file].controls[0].icon = FILE_ICON_NO_UPLOAD
        else:
            self.uploadable_files.append(file)
            self.file_rows[file].controls[0].icon = FILE_ICON_UPLOAD
            
        self.file_rows[file].update()
        
        set_up_upload_button(page_directory = self.directory, site_directory = site_directory, api_key = api_key)
        
        set_upload_button()
        upload_button.update()
            
    def _handle_directory_row_controls(self, icon_control: flet.IconButton, text_control: flet.TextButton, directory_to_handle: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
        text_control.on_click = partial(go_to_page_entry_site_upload_directory, directory_to_handle, site_directory, api_key, settings_config, settings_file_path)
         
    def _handle_directory_file_controls(self, icon_control: flet.IconButton, file: NeocitiesDirectoryEntry, site_directory: str, api_key: str):
        icon_control.on_click = partial(self._handle_file_uploadability, file, site_directory, api_key)

async def go_to_next_page(page_view: flet.PageView):
    next_page_ind = page_view.selected_index + 1

    if next_page_ind == len(page_view.controls) - 1:
        next_page_button.disabled = True

    if previous_page_button.disabled:
        previous_page_button.disabled = False
        
    await page_view.jump_to_page(next_page_ind)

async def go_to_previous_page(page_view: flet.PageView):
    previous_page_ind = page_view.selected_index - 1

    if previous_page_ind == 0:
        previous_page_button.disabled = True

    if next_page_button.disabled:
        next_page_button.disabled = False
        
    await page_view.jump_to_page(previous_page_ind)
                
def set_up_navigation_buttons(page_view: flet.PageView):
    num_pages = len(page_view.controls)
    more_than_one_page = num_pages > 1

    if more_than_one_page:
        async def entry_next_page():
            await go_to_next_page(page_view = page_view)

        async def entry_previous_page():
            await go_to_previous_page(page_view = page_view)

        next_page_button.on_click = entry_next_page
        previous_page_button.on_click = entry_previous_page
        
    next_page_button.disabled = not more_than_one_page or page_view.selected_index == num_pages - 1
    previous_page_button.disabled = page_view.selected_index == 0
    
def do_set_up_files_ui_updates():
    display_column.update()
    
    buttons_row.update()
    tab_bar.update()
                
def make_download_files_on_click(current_directory: NeocitiesDirectory, site_directory: str, api_key: str, directory_files_to_process: list[NeocitiesDirectoryEntry]):
   # Logic here run via generator: https://flet.dev/docs/cookbook/auto-update/#updating-part-way-through-a-handler
    def set_up_files_download_ui():
        download_display_text.value = f"Downloading {_calculate_num_files_to_download()} files to {site_directory}"
        
        buttons_row.visible = False
        tab_bar.disabled = True
        
        download_display_text.visible = True

        display_column.controls = [download_display_text, download_display_progress_bar, download_display_progress_text]
    
    files_largest_to_smallest = sorted(directory_files_to_process, key = lambda d: d.size_in_megabytes, reverse = True)
    
    download_files_ui_updates = [set_up_files_download_ui, do_set_up_files_ui_updates]
    
    def handle_file(file_to_download: NeocitiesDirectoryEntry):        
        path_to_directory_file = file_to_download.path_to_file
        file_name = file_to_download.filename
    
        file_directory_path = f"{site_directory}/{path_to_directory_file}"
        file_full_path = f"{file_directory_path}/{file_name}"
    
        download_display_progress_text.value = f"Downloading file: {file_full_path.replace('\\', '/')}"
        download_display_progress_text.update()
    
        neocities_file_path = f"{path_to_directory_file}/{file_name}"
        downloaded_file = neocities_download_file(api_key = api_key, path_to_file = neocities_file_path)
    
        if not os.path.exists(file_directory_path):
            os.makedirs(file_directory_path)
    
        with open(file_full_path, "wb") as downloaded_fp:
            downloaded_fp.write(downloaded_file)
    
    for file_to_download in files_largest_to_smallest:
        download_file_update = partial(handle_file, file_to_download = file_to_download)
        download_files_ui_updates.append(download_file_update)
    
    def tear_down_file_download_ui():
        current_download_directory_entries = site_download_directory_entries[current_directory]
        
        display_directory_page(directory_entries = current_download_directory_entries)
        
        display_column.update()
    
        go_from_settings(site_directory_set = True)
        tab_bar.update()
        
        buttons_row.visible = True
        buttons_row.update()
    
    download_files_ui_updates.append(tear_down_file_download_ui)
    
    def download_files():
        for download_files_ui_update in download_files_ui_updates:
            download_files_ui_update()
            yield
    
    return download_files
    
def make_upload_files_on_click(current_directory: NeocitiesDirectory, site_directory: str, api_key: str, files_to_process_to_directory: dict[NeocitiesDirectoryEntry, NeocitiesDirectory]):
    # Logic here run via generator: https://flet.dev/docs/cookbook/auto-update/#updating-part-way-through-a-handler
    def set_up_files_upload_ui():
        upload_display_text.value = f"Uploading {_calculate_num_files_to_upload()} files"
        
        upload_display_text.visible = True
        buttons_row.visible = False
    
        display_column.controls = [upload_display_text, upload_display_progress_bar, upload_display_progress_text]
    
    directory_files_to_process = files_to_process_to_directory.keys()
        
    files_largest_to_smallest = sorted(directory_files_to_process, key = lambda d: d.size_in_megabytes, reverse = True)
    
    upload_files_ui_updates = [set_up_files_upload_ui, do_set_up_files_ui_updates]
    
    def handle_file_batch(files_to_upload: list[NeocitiesDirectoryEntry]):
        file_paths_to_upload = [file_to_upload.directory_path() for file_to_upload in files_to_upload]
        
        for file_path_to_upload in file_paths_to_upload:
            upload_display_progress_text.value = f"Uploading file: {file_path_to_upload}"
            upload_display_progress_text.update()
        
        upload_result = neocities_upload_files(api_key = api_key, site_directory = site_directory, file_paths_to_upload = file_paths_to_upload)
        
        if upload_result.json()["result"] == "success":
            for file_uploaded in files_to_upload:
                file_uploaded_directory = files_to_process_to_directory[file_uploaded]
                                
                site_upload_directory_entries[file_uploaded_directory].remove_file_row(file = file_uploaded)
                site_upload_directory_entries[file_uploaded_directory].uploadable_files.remove(file_uploaded)
                        
    file_batches = [[]]
    
    for file_to_upload in files_largest_to_smallest:
        latest_batch_size_so_far = sum([batch_file.size_in_megabytes for batch_file in file_batches[-1]])
        
        if latest_batch_size_so_far + file_to_upload.size_in_megabytes < FILE_BATCH_SIZE_MB:
            file_batches[-1].append(file_to_upload)
        else:
            file_batches.append([file_to_upload])
                
    for file_batch in file_batches:
        file_upload_update = partial(handle_file_batch, files_to_upload = file_batch)
        upload_files_ui_updates.append(file_upload_update)
    
    def tear_down_file_upload_ui():
        set_upload_button()
        upload_button.update()
        
        current_upload_directory_entries = site_upload_directory_entries[current_directory]
        
        display_directory_page(directory_entries = current_upload_directory_entries)
        
        display_column.update()
    
        go_from_settings(site_directory_set = True)
        
        buttons_row.visible = True
        buttons_row.update()
        
        set_up_upload_button(page_directory = current_directory, site_directory = site_directory, api_key = api_key)
        set_upload_button()
        
        upload_button.update()
    
    upload_files_ui_updates.append(tear_down_file_upload_ui)
    
    def upload_files():
        for upload_files_ui_update in upload_files_ui_updates:
            upload_files_ui_update()
            yield
    
    return upload_files
    
def set_up_download_button(page_directory: NeocitiesDirectory, site_directory: str, api_key: str):
    directory_files_to_process = [downloadable_file for download_directory_entries in site_download_directory_entries.values() for downloadable_file in download_directory_entries.downloadable_files]
    
    on_click_download_files = make_download_files_on_click(current_directory = page_directory, site_directory = site_directory, api_key = api_key, directory_files_to_process = directory_files_to_process)
    
    download_button.on_click = on_click_download_files
    
def set_up_upload_button(page_directory: NeocitiesDirectory, site_directory: str, api_key: str):
    uploadable_files_to_directory = {uploadable_file: directory_upload_entries.directory for (directory_with_uploads, directory_upload_entries) in site_upload_directory_entries.items() for uploadable_file in directory_upload_entries.uploadable_files}
    
    on_click_upload_files = make_upload_files_on_click(current_directory = page_directory, site_directory = site_directory, api_key = api_key, files_to_process_to_directory = uploadable_files_to_directory)
    
    upload_button.on_click = on_click_upload_files
    
def update_upload_entries_with_local_files(local_files_by_site_dir: dict[NeocitiesDirectory, list[NeocitiesDirectoryEntry]], site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
    # Process files in order of directory level, from root on down.
    local_files_dirs_sorted = sorted(local_files_by_site_dir.keys(), key = lambda lfr: lfr.directory_path().count("/"))
    
    for local_files_dir in local_files_dirs_sorted:
        directories_by_parent_paths = {}
        for extant_directory in site_upload_directory_entries.keys():
            extant_directory_parent_path = extant_directory.path_to_file
            
            if extant_directory_parent_path not in directories_by_parent_paths:
                directories_by_parent_paths[extant_directory_parent_path] = [extant_directory]
            else:
                directories_by_parent_paths[extant_directory_parent_path].append(extant_directory)
            
        local_files_in_dir = local_files_by_site_dir[local_files_dir]
        
        local_file_parent_dir = find_parent_directory(neocities_directory = local_files_dir, neocities_site_directories_parents = directories_by_parent_paths)
        
        if not local_files_dir in site_upload_directory_entries.keys():
            local_directory_name = local_files_dir.filename
            
            upload_name = make_clickable_directory_name(directory_name_text = local_directory_name, directory_type = DirectoryType.UPLOAD, parent_directory = local_file_parent_dir, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path)
    
            local_files_directory_entries = UploadDirectoryEntries(directories = [], files = list(local_files_by_site_dir[local_files_dir]), directory_name = upload_name, directory = local_files_dir, parent_directory = local_file_parent_dir)
            
            site_upload_directory_entries[local_files_dir] = local_files_directory_entries
            
        parent_dir_entries = site_upload_directory_entries[local_file_parent_dir]
            
        if local_files_dir not in parent_dir_entries.directories and local_files_dir != NEOCITIES_LIST_ROOT:
            parent_dir_entries.directories.append(local_files_dir)
            
            parent_dir_entries.add_directory_row(directory_to_add = local_files_dir, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path)
                    
        local_files_in_dir = local_files_by_site_dir[local_files_dir]
        
        for local_file_in_dir in local_files_in_dir:
            if local_file_in_dir not in site_upload_directory_entries[local_files_dir].files:
                site_upload_directory_entries[local_files_dir].files.append(local_file_in_dir)
                
                site_upload_directory_entries[local_files_dir].add_file_row(file = local_file_in_dir, site_directory = site_directory, api_key = api_key)
    
def make_on_refresh_upload(current_directory: NeocitiesDirectory, site_directory: str, api_key: str, settings_config: configparser.ConfigParser, settings_file_path: str):
    refresh_upload_ops = []
    
    next_needed_disabling = False
    prev_needed_disabling = False
    
    upload_needed_disabling = False
    
    def set_refresh_progress():
        refresh_uploads_button.disabled = True
        
        if not next_page_button.disabled:
            next_page_button.disabled = True
            next_needed_disabling = True
            
        if not previous_page_button.disabled:
            previous_page_button.disabled = True
            prev_needed_disabling = True
            
        settings_button.disabled = True
        
        if not upload_button.disabled:
            upload_button.disabled = True
            upload_needed_disabling = True
        
        site_upload_directory_entries[current_directory].directory_name.disabled = True
            
        display_column.controls = [flet.ProgressRing()]
        
    def refresh_upload():
        local_files_by_site_dir = determine_local_files_info(site_directories = tuple(site_upload_directory_entries.keys()), site_directory = site_directory, api_key = api_key)
    
        update_upload_entries_with_local_files(local_files_by_site_dir = local_files_by_site_dir, site_directory = site_directory, api_key = api_key, settings_config = settings_config, settings_file_path = settings_file_path)
        
    def set_up_upload_view():
        current_directory_upload_entries = site_upload_directory_entries[current_directory]
        current_directory_latest_page_view = current_directory_upload_entries.get_latest_page_view()
        
        display_column.controls = [current_directory_upload_entries.directory_name, current_directory_latest_page_view]
        
        set_up_navigation_buttons(page_view = current_directory_latest_page_view)
        
        set_up_upload_button(page_directory = current_directory, site_directory = site_directory, api_key = api_key)
                
        set_upload_button()
        
        refresh_uploads_button.disabled = False
        
        if next_needed_disabling:
            next_page_button.disabled = False
            
        if prev_needed_disabling:
            previous_page_button.disabled = False
            
        settings_button.disabled = False
        
        if upload_needed_disabling:
            upload_button.disabled = False
        
        site_upload_directory_entries[current_directory].directory_name.disabled = False
        
    refresh_upload_ops = [set_refresh_progress, display_column.update, buttons_row.update, refresh_upload, set_up_upload_view, display_column.update, buttons_row.update]
        
    def on_refresh_upload():
        for refresh_upload_op in refresh_upload_ops:
            refresh_upload_op()
            yield
    
    return on_refresh_upload
    
async def main(page: flet.Page):
    storage_paths = flet.StoragePaths()

    settings_file_directory = await storage_paths.get_application_support_directory()
    settings_file_path = f"{settings_file_directory}\\{SETTINGS_FILE}"

    settings_file_config = configparser.ConfigParser()
                
    if os.path.exists(settings_file_path):
        settings_file_config.read(settings_file_path)
        default_settings = settings_file_config[SETTINGS_FILE_DEFAULT]

        site_directory = default_settings.get(SETTINGS_FILE_SITE_DIRECTORY, "")
        api_key = default_settings.get(SETTINGS_FILE_API_KEY, "")
        
        page_can_be_displayed = SETTINGS_FILE_API_KEY in default_settings

        if page_can_be_displayed:
            make_site_download_upload_data(api_key = api_key, site_directory = site_directory, settings_config = settings_file_config, settings_file_path = settings_file_path)
            
            if site_download_directory_entries:
                next_page_button.visible = True
                previous_page_button.visible = True
            
                if site_directory:
                    download_button.visible = True
                    upload_button.visible = True
                    
                    toggle_all_none_button.visible = True
                    toggle_all_none_button.content = DESELECT_ALL_BUTTON_TEXT
                
                if site_upload_directory_entries:
                    refresh_uploads_button.visible = True
                    upload_button.visible = True
            
        _set_buttons_row_offset(to_settings = False, site_directory_set = bool(site_directory))

        set_up_download_display(site_directory = site_directory, download_directory = NEOCITIES_LIST_ROOT, api_key = api_key, settings_file_path = settings_file_path, to_settings = False)
    
        update_ui_buttons(page_entry_directory = NEOCITIES_LIST_ROOT, directory_type = DirectoryType.DOWNLOAD, download_directory = NEOCITIES_LIST_ROOT, upload_directory = NEOCITIES_LIST_ROOT, site_directory = site_directory, api_key = api_key, settings_config = settings_file_config, settings_file_path = settings_file_path, no_page_previously_displayed = page_can_be_displayed)
    else:
        update_ui_buttons(page_entry_directory = NEOCITIES_LIST_ROOT, directory_type = DirectoryType.DOWNLOAD, download_directory = NEOCITIES_LIST_ROOT, upload_directory = NEOCITIES_LIST_ROOT, site_directory = "", api_key = "", settings_config = settings_file_config, settings_file_path = settings_file_path, no_page_previously_displayed = True)
        
        buttons_row.controls = [settings_button]
        buttons_row.offset = SETTINGS_OFFSET
    
    toggle_all_none_button.on_click = partial(on_click_toggle_all_none, current_directory = NEOCITIES_LIST_ROOT)

    page.title = GUI_TITLE

    page.window.width = GUI_WIDTH
    page.window.height = GUI_HEIGHT

    page.window.maximizable = False

    content = flet.Column(controls = [tabs, display_column, buttons_row])

    page.add(
        flet.SafeArea(
            content = content
        )
    )

if __name__ == "__main__":
    flet.run(main)
