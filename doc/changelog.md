# Change Log
All notable changes to this project will be documented in this file.
 
The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [1.1.0] - xxxx-xx-xx

### Added

### Changed
- Draft delivery extensions can now run in parallel without the risk of overwriting each other.
  - Since extensions are queued, a single extension failure (duplicates or S3 unavailable) is not immediatelly communicated to the user, but rather the user is recommended to double-check the draft delivery status against the expected number of operations / files before publishing.

### Fixed

## [1.0.0] - 2026-12-02

1.0.0 release of the copernicusmarine-delivery tool!

### Added
 
### Changed
 
### Fixed