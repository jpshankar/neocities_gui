# Neocities GUI

It's a GUI for Neocities functionality that leverages its [API](https://neocities.org/api).

You'll need to set your API key in Settings:

![Settings](screenshots/settings.png)
![API key in Settings](screenshots/api_key.png)

(See [Neocities docs](https://neocities.org/api#quick-start) for how to get it.)

## Download

To do this, you'll have to set the directory to download to.

![Download dir in settings](screenshots/download_directory.png)

Once you've done that, you'll see a list of all the files you can download:

![Files to download](screenshots/files_to_download.png)

You can toggle individual files

![Single file toggled](screenshots/file_toggled.png)

and whole directories

![Directory toggled](screenshots/directory_toggled.png)

You can click on directories to see their contents

![Directory clicked on](screenshots/directory_clicked_on.png)

You always know if you're at the " root " or in a subdirectory, and which site you're working with, by the header at the top. 

If you're in a subdirectory, you can navigate back to the previous one by clicking on the header.

When you're ready to download your files, click on the download button:

![Download button](screenshots/download_button.png)

(" Download.. files " tells you how many files are selected for download.)

and they'll be downloaded:

![Downloading](screenshots/downloading.gif)

## Upload

Setting your API key and download directory allows this app to understand which files present in the latter have not already been uploaded to your site.

You can see these files in the Upload tab, where you can toggle whether or not they'll be uploaded.

![Upload toggling](screenshots/upload_toggling.gif)

Clicking the Refresh button updates the app's understanding of the unuploaded files present in your download directory:

![Refreshing](screenshots/refreshing.gif)

When you're ready to upload your files, click on the upload button:

![Upload button](screenshots/upload_button.png)

and they'll be uploaded:

![Uploaded files](screenshots/uploaded_files.png)

# To Be Added

- Deletion
- Upload refresh button reflecting file deletion
