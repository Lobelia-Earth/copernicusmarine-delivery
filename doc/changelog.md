# Change Log
All notable changes to this project will be documented in this file.
 
The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [1.1.0] - xxxx-xx-xx

### Added
- Local paths vs S3 Keys:
  - Added new type `FileMapping{source: str, destination: str}` for those use cases where local directories' structures can't replicate what is expected in the destination S3 buckets. It does not allow for `anchor` to be set.
  - This can be used in the Python Interface `Upload` or `Delivery` command, as well as in the CLI's `delivery` command.
  - The original approach where files are listed as a list of file paths, which mimes the S3 Bucket structure still remains.
  - Only one approach, either `list[path]` or `list[FileMapping]` can be specified per operation.
  - See [Choosing the destination: source and destination](concepts.md#choosing-the-destination-source-and-destination) for details.

### Changed
- Draft delivery extensions can now run in parallel without the risk of overwriting each other.
  - Since extensions are queued, a single extension failure (duplicates or S3 unavailable) is not immediatelly communicated to the user, but rather the user is recommended to double-check the draft delivery status against the expected number of operations / files before publishing.

### Fixed

## [1.0.0] - 2026-12-02

1.0.0 release of the copernicusmarine-delivery tool!

### Added
 
### Changed
 
### Fixed