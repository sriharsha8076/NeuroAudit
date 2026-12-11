"""Pydantic models for parsed repository artifacts with 1-indexed line evidence."""

from typing import Any, Literal
from pydantic import BaseModel, Field


class JavaAnnotationInfo(BaseModel):
    """Parsed Java annotation on a type, field, method, or parameter."""

    name: str
    raw: str
    arguments: dict[str, str] = Field(default_factory=dict)
    line_start: int
    line_end: int


class JavaFieldInfo(BaseModel):
    """Parsed Java class field or record component."""

    name: str
    field_type: str
    modifiers: list[str] = Field(default_factory=list)
    annotations: list[JavaAnnotationInfo] = Field(default_factory=list)
    initializer: str | None = None
    comment: str | None = None
    line_start: int
    line_end: int


class JavaParamInfo(BaseModel):
    """Parsed Java method parameter."""

    name: str
    param_type: str
    annotations: list[JavaAnnotationInfo] = Field(default_factory=list)


class JavaCallInfo(BaseModel):
    """Method invocation observed inside a Java method body."""

    target: str | None = None
    method_name: str
    arguments_raw: str = ""
    line_start: int
    line_end: int


class JavaObjectCreationInfo(BaseModel):
    """Constructor instantiation (new Type(...)) inside a Java method body."""

    type_name: str
    arguments_raw: str = ""
    line_start: int
    line_end: int


class JavaLocalVarInfo(BaseModel):
    """Local variable declaration inside a Java method body."""

    name: str
    var_type: str
    initializer: str | None = None
    line_start: int
    line_end: int


class JavaCommentInfo(BaseModel):
    """Comment observed inside a Java method or class body."""

    text: str
    line_start: int
    line_end: int


class JavaConditionInfo(BaseModel):
    """Branch or guard condition observed inside a Java method."""

    expression: str
    throws_exception: bool = False
    returns_early: bool = False
    line_start: int
    line_end: int


class JavaStaticBlockInfo(BaseModel):
    """Static initializer block within a Java type (often populating transition maps)."""

    calls: list[JavaCallInfo] = Field(default_factory=list)
    line_start: int
    line_end: int


class JavaMethodInfo(BaseModel):
    """Parsed Java method declaration."""

    name: str
    return_type: str
    modifiers: list[str] = Field(default_factory=list)
    annotations: list[JavaAnnotationInfo] = Field(default_factory=list)
    parameters: list[JavaParamInfo] = Field(default_factory=list)
    calls: list[JavaCallInfo] = Field(default_factory=list)
    object_creations: list[JavaObjectCreationInfo] = Field(default_factory=list)
    local_variables: list[JavaLocalVarInfo] = Field(default_factory=list)
    conditions: list[JavaConditionInfo] = Field(default_factory=list)
    inline_comments: list[JavaCommentInfo] = Field(default_factory=list)
    comment: str | None = None
    line_start: int
    line_end: int


class JavaTypeInfo(BaseModel):
    """Parsed Java class, interface, record, or enum."""

    kind: Literal["class", "interface", "record", "enum"]
    name: str
    annotations: list[JavaAnnotationInfo] = Field(default_factory=list)
    fields: list[JavaFieldInfo] = Field(default_factory=list)
    enum_constants: list[str] = Field(default_factory=list)
    constructors: list[JavaMethodInfo] = Field(default_factory=list)
    methods: list[JavaMethodInfo] = Field(default_factory=list)
    static_blocks: list[JavaStaticBlockInfo] = Field(default_factory=list)
    comment: str | None = None
    line_start: int
    line_end: int


class ParsedJavaFile(BaseModel):
    """Structured parse output for a Java source file."""

    package: str | None = None
    imports: list[str] = Field(default_factory=list)
    types: list[JavaTypeInfo] = Field(default_factory=list)


class PomDependencyInfo(BaseModel):
    """Maven dependency entry extracted from pom.xml."""

    group_id: str
    artifact_id: str
    version: str | None = None
    scope: str | None = None
    line_start: int
    line_end: int


class PomModuleInfo(BaseModel):
    """Maven submodule reference extracted from pom.xml."""

    name: str
    line_start: int
    line_end: int


class ParsedPomFile(BaseModel):
    """Structured parse output for a Maven pom.xml file."""

    group_id: str | None = None
    artifact_id: str | None = None
    version: str | None = None
    packaging: str = "jar"
    name: str | None = None
    parent_group_id: str | None = None
    parent_artifact_id: str | None = None
    parent_version: str | None = None
    modules: list[PomModuleInfo] = Field(default_factory=list)
    dependencies: list[PomDependencyInfo] = Field(default_factory=list)


class YamlEntryInfo(BaseModel):
    """Flattened YAML key-value entry with source line range."""

    key_path: str
    value: Any = None
    line_start: int
    line_end: int


class ParsedYamlFile(BaseModel):
    """Structured parse output for YAML configuration files."""

    entries: list[YamlEntryInfo] = Field(default_factory=list)


class JsonFieldInfo(BaseModel):
    """Top-level key or JSON Schema property with source line range."""

    name: str
    value_type: str
    description: str | None = None
    unit: str | None = None
    line_start: int
    line_end: int


class ParsedJsonFile(BaseModel):
    """Structured parse output for JSON data or JSON Schema files."""

    root_kind: Literal["object", "array", "json_schema", "scalar"]
    keys: list[JsonFieldInfo] = Field(default_factory=list)
    schema_properties: list[JsonFieldInfo] = Field(default_factory=list)


class OpenApiEndpointInfo(BaseModel):
    """Endpoint path and HTTP operation from an OpenAPI/Swagger spec."""

    method: str
    path: str
    operation_id: str | None = None
    summary: str | None = None
    request_schema: str | None = None
    response_schema: str | None = None
    line_start: int
    line_end: int


class OpenApiSchemaInfo(BaseModel):
    """Component schema definition in an OpenAPI/Swagger spec."""

    name: str
    properties: list[JsonFieldInfo] = Field(default_factory=list)
    line_start: int
    line_end: int


class ParsedOpenApiFile(BaseModel):
    """Structured parse output for OpenAPI/Swagger specs."""

    spec_version: str
    title: str | None = None
    endpoints: list[OpenApiEndpointInfo] = Field(default_factory=list)
    schemas: list[OpenApiSchemaInfo] = Field(default_factory=list)


class SqlColumnInfo(BaseModel):
    """Column definition inside a SQL CREATE TABLE statement."""

    name: str
    data_type: str
    constraints: list[str] = Field(default_factory=list)
    line_start: int
    line_end: int


class SqlTableInfo(BaseModel):
    """SQL table definition extracted from DDL."""

    table_name: str
    columns: list[SqlColumnInfo] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    line_start: int
    line_end: int


class ParsedSqlFile(BaseModel):
    """Structured parse output for SQL migration/schema files."""

    tables: list[SqlTableInfo] = Field(default_factory=list)


class MarkdownHeadingInfo(BaseModel):
    """Markdown ATX heading with line location."""

    level: int
    text: str
    line_start: int
    line_end: int


class MarkdownCodeBlockInfo(BaseModel):
    """Fenced code block inside a Markdown document."""

    language: str | None = None
    line_start: int
    line_end: int


class MarkdownBulletInfo(BaseModel):
    """Markdown list item representing documentation or business rules."""

    text: str
    line_start: int
    line_end: int


class ParsedMarkdownFile(BaseModel):
    """Structured parse output for Markdown documentation."""

    headings: list[MarkdownHeadingInfo] = Field(default_factory=list)
    bullets: list[MarkdownBulletInfo] = Field(default_factory=list)
    code_blocks: list[MarkdownCodeBlockInfo] = Field(default_factory=list)


class ParsedDocument(BaseModel):
    """Wrapper holding normalized parse output for any ingested file."""

    file_type: str
    data: dict[str, Any] = Field(default_factory=dict)
    parse_error: str | None = None
