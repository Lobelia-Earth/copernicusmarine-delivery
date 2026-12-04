# Concepts

## Operations

Operations are the processes you want to run through the ingestion platform.
Two types of operations are currently supported:

- **upload**: uploads local files to the ingestion system. Once validated, those files are published to the Copernicus Marine Data system and become accessible to the public and to all other services.
- **delete**: requests the deletion of files that are present in Copernicus Marine Data.

## Delivery

A delivery is a list of "uploads" and "deletes" that are **run sequentially**. If you start uploads and deletes as separate deliveries, they will be processed in parallel. A delivery forces the system to run these operations sequentially instead.

Deliveries are defined at the datasetID level, i.e. if you need to submit operations for two distinct datasets, then two deliveries must be submitted.

```{note}
When using the "upload" and "delete" functions directly, you submit a delivery of one operation.
```

### Draft delivery

A delivery is normally uploaded and published in one step. A **draft delivery** is built in steps instead: you create the draft, extend it as many times as needed, and publish it at the end. The files are uploaded and saved in the draft as you go, but nothing is published until you publish the draft. The delivery then runs as a single delivery, with all its operations in the order they were added.

Use a draft delivery when you cannot submit all the files at once:

- **Files produced at different times.** If the files of a product are not ready together, push them to the draft as they become available and publish once the last one is uploaded. The draft holds them until then: nothing reaches the MDS before you publish it.
- **Unreliable connections.** Uploads are partial by default: the files that fail are skipped and the others are kept (unless you ask to stop at the first error with `--raise-on-upload-error` or `raise_on_upload_error=True`). With a draft, you extend it again with only the files that failed, instead of repeating the whole delivery until every file uploads in a single attempt.

Do not use a draft delivery if you need the data published immediately. It takes more work on your side: you keep the delivery ID, extend the draft, and publish it yourself. The [delivery limits](best-practices.md#delivery-limits) also apply to the draft as a whole, not to each extension. For an immediate publication, use the delivery, upload or delete commands.

See [draft deliveries](draft-deliveries.md) to create, extend and publish a draft.

(delivery-status)=

### Delivery status

A delivery has one of these five statuses:

- **pending**: the delivery has been received by the ingestion system and is waiting to be validated.
- **validated**: the ingestion system has validated the delivery. It checks, among other things, that the product and dataset IDs are valid, that the delivery is within the [limits](best-practices.md#delivery-limits), that the uploaded files are in the ingestion system with the expected checksum, and that the files to delete exist in the MDS. The files have not reached the MDS yet.
- **published**: all the files have reached their destination in the MDS.
- **partially-failed**: only some of the operations of the delivery succeeded. The error message of the delivery and the error of each file tell what failed.
- **failed**: something went wrong along the way, for example the validation did not pass.

`published`, `partially-failed` and `failed` are the final statuses. A delivery goes from `pending` to `validated` to `published` or `partially-failed`, or to `failed` at any point.

```{note}
For a `partially-failed` or `failed` delivery, the status comes with an error message. The error of each file can be seen with `--show-all` in the [status command](command-line-interface/usage.md#delivery-status-command). In Python, the error message is the `error_message` of the object returned by `delivery_status`.
```

```{note}
In Python, `delivery_status` and `list_deliveries` return [`DeliveryModel`](#copernicusmarine_delivery.DeliveryModel) objects. Their `status` field is a [`DeliveryStatus`](#copernicusmarine_delivery.DeliveryStatus). This can be helpful if "waiting" for status to change in order to perform another action.
```

### Extra validation of data publication in MDS

You can run an extra test to validate the publication of the delivery, once it is marked as `published`.
Use the `copernicusmarine` toolbox to get the published native files:

```bash
copernicusmarine get --dataset-id DATASET_ID --staging --dry-run --filter "*FILTER_TO_NARROW_SEARCH*"
```

For further information, please refer to the official “MDS Upload Validation Process” document.

(file-paths-and-anchors)=

## Folder structure and path

Let's define the different paths you can encounter:

- **Relative local path**: path to a file present in the system relative to the working directory.
- **Absolute local path**: absolute path to a file present in the system.
- **S3 MDS path**: S3 key of the file published in MDS buckets. Usually in the form: `productID/datasetID/some/folders/filename.nc`
- **S3 MDS suffix**: the S3 key suffix of the file, the part that is decided by the producers. From the example above it would be: `some/folders/filename.nc`.

Right now, the ingestion system (OPDV) only accepts **S3 MDS suffixes**.

Right now, `copernicusmarine-delivery` accepts the following:

- For the **upload**, you can specify an `anchor` (which can differ per operation) together with the list of file paths. The `anchor` is optional. The file path can then be:
  - a **relative local path** without `anchor`, in which case **the file will be published with the same folder structure.** For example, if the source is `my/local/folder/filename.nc`, then in MDS the file will be published with the key: `productID/datasetID/my/local/folder/filename.nc`.
  - a **relative local path** with `anchor`, in which case **the file will be published with the same folder structure AFTER the anchor**. For example, if the source is `my/local/folder/filename.nc` and the anchor is `local`, then in MDS the file will be published with the key: `productID/datasetID/folder/filename.nc`.
  - an **absolute path** without `anchor`. This is rejected: an absolute path needs an `anchor`.
  - an **absolute path** with `anchor`. This behaves the same as a relative local path with an anchor, and **the file will be published with the same folder structure AFTER the anchor**.

It is **highly recommended** to use either relative local paths that match the folder structure (suffix) in S3 MDS, or an `anchor`, to prevent leaking the local folder structure to S3.

- For the **delete**, you have to pass the **S3 MDS suffix** (i.e. without datasetID and productID). For example, `some/folders/filename.nc` would work, whereas `filename.nc` and `productID/datasetID/some/folders/filename.nc` would not.

Whatever the input, all output paths from the toolbox will be S3 MDS suffixes for the OPDV to ingest.

```{note}
The fact that OPDV takes S3 MDS suffixes as input is an internal detail.
However, what the toolbox accepts as input can be changed.
We want to add a way to pass a local path and an S3 MDS structure at some point.
If you have any suggestions about this, don't hesitate to share.
```

### Using the anchor

The local path of a file is not always the path you want in the MDS. The `anchor` tells the tool **which folder of the local path is the "root" of your dataset**. Everything up to and including the anchor is dropped; everything after it is kept as the S3 MDS suffix.

```text
local path:     /data/my_project/run_42/dataset1/2024/01/file.nc
anchor:         dataset1
                └────────── dropped ───────────┘└──── kept ────┘
S3 MDS suffix:  2024/01/file.nc
S3 MDS key:     productID/datasetID/2024/01/file.nc
```

Think of the anchor as a marker you stick in the path: "my dataset starts right after this folder".

Rules:

- The anchor is a **folder name**, not a partial path or a pattern. It must match a full folder name of the path (`local` matches `my/local/folder`, but not `my/localhost/folder`).
- It must be present in the path of **every file of the operation**. Otherwise, the delivery is rejected with `Expected anchor (...) was not found in local path`.
- If the folder name appears more than once in a path, the **first** occurrence is used.
- The anchor is set **per upload operation**: different operations of the same delivery can use different anchors.
- The anchor is only used by **upload**. For delete, you pass the S3 MDS suffix directly.
- The anchor can only be used when the files are plain paths. It cannot be combined with [source/destination pairs](#choosing-the-destination-source-and-destination).
- Without anchor, the full relative path is kept. Absolute paths are rejected.

More examples:

```text
# relative path, no anchor: the whole path is kept
local path:     dataset1/2024/file.nc
s3 mds suffix:  dataset1/2024/file.nc

# relative path, anchor
local path:     my/local/folder/filename.nc
anchor:         local
s3 mds suffix:  folder/filename.nc

# absolute path, anchor: the part before the anchor (the machine-specific part) is gone
local path:     /home/me/exports/dataset1/file.nc
anchor:         dataset1
s3 mds suffix:  file.nc

# the same anchor can serve files in different subfolders
local paths:    /data/dataset1/2024/a.nc  and  /data/dataset1/2025/b.nc
anchor:         dataset1
s3 mds suffixes: 2024/a.nc  and  2025/b.nc
```

### Choosing the destination: source and destination

Instead of a plain path, an upload file can be a **source/destination pair**: `source` is the local path of the file, and `destination` is the S3 MDS suffix you want, exactly as written. Use it when the local layout does not match the one you want in MDS and an `anchor` is not enough.

```text
source:         /data/run_42/output_final.nc
destination:    2024/01/file.nc
S3 MDS key:     productID/datasetID/2024/01/file.nc
```

Rules:

- The `destination` must be a valid S3 MDS suffix: without productID or datasetID, and not an absolute path.
- **An upload operation takes either plain paths or source/destination pairs, never a mix of both.** Mixing them in the same operation is rejected. Use two upload operations in the same delivery if you need both.
- The `anchor` only applies to plain paths. Setting it on an operation with source/destination pairs is rejected.

### Using symbolic links

Soft symbolic links are also accepted, in case your local folder structure can't match the delivery one, not even with the `anchor`. Create a folder of links with the layout you want and upload from it. The S3 MDS suffix is computed from the **path of the link**, not from the path of the file it points to.

```bash
# real file, wherever it lives
ls /internal/exports/run_42/file_01.nc

# links with the layout you want
mkdir -p /data/cmems/my_dataset/2024
ln -s /internal/exports/run_42/file_01.nc /data/cmems/my_dataset/2024/file_01.nc
```

```yaml
delivery:
  - operation: upload
    anchor: my_dataset
    files:
      - /data/cmems/my_dataset/2024/file_01.nc
```

```text
link path:      /data/cmems/my_dataset/2024/file_01.nc
anchor:         my_dataset
S3 MDS suffix:  2024/file_01.nc    (nothing of /internal/exports/run_42 is leaked)
```

Notes:

- Pass the **link** path, not its target. Do not resolve the path (e.g. `Path.resolve()`, `os.path.realpath`) beforehand: that would give back the target path.
- A broken link (missing target) is rejected as a file that does not exist.

### Delivery file (YAML)

The `delivery` command takes a YAML file describing the operations to run, in order.

Schema:

```yaml
delivery:                      # required. List of operations, run in order
  - operation: <operation>     # required. "upload" | "delete"
    files: [<string>, ...]     # required. Local paths (upload) or S3 MDS suffixes (delete)
    anchor: <string>           # optional. upload only. Folder name in the local paths
```

For `upload`, `files` can instead be a list of `{source, destination}` pairs (see [source and destination](#choosing-the-destination-source-and-destination)).

```{warning}
Plain paths and pairs cannot be mixed in the same operation, and `anchor` cannot be used with pairs.
```

```yaml
delivery:
  - operation: upload
    files:
      - source: /data/run_42/output_final.nc
        destination: 2024/01/file.nc
      - source: /data/run_42/output_final_2.nc
        destination: 2024/02/file.nc
```

Also, note that because [JSON is a subset of YAML](https://yaml.org/spec/1.2.1/#id2759572) you can also write this file in JSON format:

```json
{
  "delivery": [
    {
      "operation": "upload",
      "files": ["file_1", "file_2", "..."],
      "anchor": "dataset_id"
    }
  ]
}
```

Example:

```yaml
delivery:
  - operation: delete
    files:
      - 2024/01/old.nc
  - operation: upload
    anchor: dataset1
    files:
      - /data/dataset1/2024/01/file.nc
```

| Field | Required | Applies to | Description |
| --- | --- | --- | --- |
| `delivery` | yes | | List of operations. They run in the order they are written. |
| `operation` | yes | | `upload` or `delete`. |
| `files` | yes | both | For `upload`, local file paths (relative or absolute), or `source`/`destination` pairs, but not both in the same operation. For `delete`, [S3 MDS suffixes](#folder-structure-and-path). |
| `anchor` | no | `upload` | Folder name that marks where the S3 MDS suffix starts. Only with plain paths. See [using the anchor](#using-the-anchor). |

The product and the dataset are not part of the file: they are passed with `--product-id` and `--dataset-id`, which is why a delivery file is always for one dataset.

The YAML file is only needed for the command line. With the Python interface you don't write any file: the delivery is built in memory by the `Delivery` object, from the `Upload` and `Delete` operations you pass to it. `Upload` has the `anchor` argument, and the operations run in list order.

The same delivery in Python:

```python
from copernicusmarine_delivery import Delivery, Upload, Delete

Delivery(
    operations=[
        Delete(files=["2024/01/old.nc"]),
        Upload(files=["/data/dataset1/2024/01/file.nc"], anchor="dataset1"),
    ]
)
```
