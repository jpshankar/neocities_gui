from dataclasses import dataclass, field
import requests

from uuid import uuid4, UUID

LIST_URL = "https://neocities.org/api/list"
INFO_URL = "https://neocities.org/api/info"

DOWNLOAD_FILE_URL = "https://neocities.org/api/download"
HASH_CHECK_URL = "https://neocities.org/api/upload_hash"

UPLOAD_FILE_URL = "https://neocities.org/api/upload"

ROOT_FILENAME = "root"

@dataclass(frozen=True)
class NeocitiesDirectory:
    filename: str
    path_to_file: str

    def __eq__(self, other):
        return self.filename == other.filename and self.path_to_file == other.path_to_file
        
    def directory_path(self):
        directory_path_prefix = f"{self.path_to_file}/" if self.path_to_file else ""
        directory_filename = self.filename if self.filename != ROOT_FILENAME else ""
        
        return f"{directory_path_prefix}{directory_filename}"
        
NEOCITIES_LIST_ROOT = NeocitiesDirectory(filename = ROOT_FILENAME, path_to_file = "")

type NeocitiesDirectoryContent = NeocitiesDirectoryEntry | NeocitiesDirectory

@dataclass(frozen=True)
class NeocitiesDirectoryEntry:
    filename: str
    path_to_file: str
    
    sha1_hash: str

    size_in_megabytes: float

    def __eq__(self, other):
        return self.filename == other.filename and self.path_to_file == other.path_to_file
        
    def directory_path(self):
        directory_path_prefix = f"{self.path_to_file}/" if self.path_to_file else ""
        return f"{directory_path_prefix}{self.filename}"
        
@dataclass(frozen=True)
class NeocitiesSiteInfo:
    site_directories: dict[NeocitiesDirectory, list[NeocitiesDirectoryContent]]
    site_directories_by_parent_paths: dict[str, NeocitiesDirectory]

@dataclass(frozen=True)
class FilesWithHash:
    file_path: str
    sha1_hash: str

@dataclass(frozen=True)
class FilesNeedingUploadState:
    upload_needed: tuple[str]
    upload_not_needed: tuple[str]

def _add_or_append_directory_entry(directory_dict: dict[NeocitiesDirectory, list[NeocitiesDirectoryContent]], parent_directory: NeocitiesDirectory, directory_entry: NeocitiesDirectoryEntry | NeocitiesDirectory):
    if parent_directory in directory_dict:
        if directory_entry not in directory_dict[parent_directory]:
            directory_dict[parent_directory].append(directory_entry)
    else:
        directory_dict[parent_directory] = [directory_entry]

def _make_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key.strip()}"}
    
def _entry_is_under_directory(entry: NeocitiesDirectoryContent, directory_path: str):
    return entry.path_to_file == directory_path
    
def list_files(api_key: str) -> dict[NeocitiesDirectory, list[NeocitiesDirectoryContent]]:
    headers = _make_headers(api_key = api_key)
    list_result = requests.get(url = LIST_URL, headers = headers)

    if list_result.ok:
        listed_files = list_result.json()["files"]
        
        listed_files_by_directory = {}

        directories = []
        files = []

        for listed_file in listed_files:
            listed_file_path = listed_file["path"]
            last_separator_ind = listed_file_path.rfind("/")
            
            listed_file_not_at_root = last_separator_ind != -1
            
            listed_file_path_to = listed_file_path[:last_separator_ind] if listed_file_not_at_root else ""
            listed_file_name = listed_file_path[last_separator_ind+1:] if listed_file_not_at_root else listed_file_path
            
            if listed_file["is_directory"]:
                directory = NeocitiesDirectory(filename = listed_file_name, path_to_file = listed_file_path_to)
                
                directories.append(directory)
            else:
                file = NeocitiesDirectoryEntry(filename = listed_file_name, path_to_file = listed_file_path_to, sha1_hash = listed_file["sha1_hash"], size_in_megabytes = listed_file["size"] / 1000)
                                
                files.append(file)
                
        site_root_items = []
                
        for directory in directories:
            directory_entries = []
            
            directory_path_prefix = f"{directory.path_to_file}/" if directory.path_to_file else ""
            
            directory_path = f"{directory_path_prefix}{directory.filename}"
            
            directories_in_directory = filter(lambda d: _entry_is_under_directory(entry = d, directory_path = directory_path), directories)
            
            directory_entries.extend(directories_in_directory)
            
            files_in_directory = filter(lambda f: _entry_is_under_directory(entry = f, directory_path = directory_path), files)
            
            directory_entries.extend(files_in_directory)
            
            listed_files_by_directory[directory] = directory_entries
            
            if not directory_path_prefix:
                site_root_items.append(directory)
            
        for file in files:
            if not file.path_to_file:
                site_root_items.append(file)
              
        listed_files_by_directory[NEOCITIES_LIST_ROOT] = site_root_items
        
        directories_by_parent_paths = {}
        
        for directory in listed_files_by_directory.keys():
            directory_path_to_file = directory.path_to_file
            if directory_path_to_file in directories_by_parent_paths:
                directories_by_parent_paths[directory_path_to_file].append(directory)
            else:
                directories_by_parent_paths[directory_path_to_file] = [directory]
        
        return NeocitiesSiteInfo(site_directories = listed_files_by_directory, site_directories_by_parent_paths = directories_by_parent_paths)
    else:
        print(f"{LIST_URL} {headers} request failed")
        return NeocitiesSiteInfo(site_directories = {}, site_directories_by_parent_paths = {})

def info(api_key: str):
    headers = _make_headers(api_key = api_key)
    return requests.get(url = INFO_URL, headers = headers)

def download_file(api_key: str, path_to_file: str) -> bytes:
    headers = _make_headers(api_key = api_key)
    url = f"{DOWNLOAD_FILE_URL}?path={path_to_file}"

    response = requests.get(url = url, headers = headers)
    return response.content

def files_need_upload_check(api_key: str, file_paths: tuple[FilesWithHash]) -> FilesNeedingUploadState:
    headers = _make_headers(api_key = api_key)
    params = {file_path.file_path: file_path.sha1_hash for file_path in file_paths}

    response = requests.post(url = HASH_CHECK_URL, headers = headers, params = params)

    if response.ok:
        check_results = response.json()["files"]

        upload_needed = []
        upload_not_needed = []

        for (checked_file, does_not_need_upload) in check_results.items():
            if does_not_need_upload:
                upload_not_needed.append(checked_file)
            else:
                upload_needed.append(checked_file)

        return FilesNeedingUploadState(upload_needed = tuple(upload_needed), upload_not_needed = tuple(upload_not_needed))
    else:
        print(f"{HASH_CHECK_URL} {headers} {response}")
        return FilesNeedingUploadState(upload_needed = tuple(), upload_not_needed = tuple())
        
def upload_files(api_key: str, site_directory: str, file_paths_to_upload: list[str]):
    files_to_upload = {}
    for file_path_to_upload in file_paths_to_upload:
        full_file_path = f"{site_directory}/{file_path_to_upload}"
        with open(full_file_path, "rb") as file_fp:
            file_data = file_fp.read()
            files_to_upload[file_path_to_upload] = file_data
             
    headers = _make_headers(api_key = api_key)
    return requests.post(url = UPLOAD_FILE_URL, headers = headers, files = files_to_upload)
     