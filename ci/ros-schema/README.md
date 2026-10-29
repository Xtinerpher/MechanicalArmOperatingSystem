# ROS package XML schema

These unmodified schemas come from `ros-infrastructure/rep`, commit
`11ca24a41f31480dfb9562ba99f2a5b93d3ebda5`, under `xsd/`.
`SHA256SUMS` records their contents. Update both files from a reviewed upstream commit.

The XML catalog resolves the package.xml schema URL to the local copy. Container
tests can validate manifests without relying on Docker Desktop's HTTP proxy or
the ROS download server. Invalid manifests still fail schema validation.
