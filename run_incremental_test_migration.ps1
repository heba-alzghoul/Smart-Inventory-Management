$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
    throw 'Run this migration script from its saved repository location.'
}

$RepositoryPath = $PSScriptRoot
$BackendPath = Join-Path $RepositoryPath 'backend'
$MigrationTarget = 'a47c91de503b'
$LocationPushed = $false
$TempPythonScript = $null
$SecureUsername = $null
$SecurePassword = $null
$Username = $null
$Password = $null
$EscapedUsername = $null
$EscapedPassword = $null
$DatabaseUrlWasDefined = Test-Path Env:\DATABASE_URL
$OriginalDatabaseUrl = $env:DATABASE_URL
$TestDatabaseUrlWasDefined = Test-Path Env:\TEST_DATABASE_URL
$OriginalTestDatabaseUrl = $env:TEST_DATABASE_URL

function Test-PythonCandidate {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Executable,
        [string[]]$PrefixArguments = @()
    )

    $ProbeArguments = @()
    $ProbeArguments += $PrefixArguments
    $ProbeArguments += @(
        '-c',
        'import sys, alembic, pydantic_settings, psycopg, sqlalchemy; print(sys.version_info.major * 100 + sys.version_info.minor)'
    )

    try {
        $ProbeOutput = & $Executable @ProbeArguments 2>$null
        $ProbeExitCode = $LASTEXITCODE
        return (
            $ProbeExitCode -eq 0 -and
            (($ProbeOutput | Out-String).Trim() -eq '314')
        )
    }
    catch {
        return $false
    }
}

function Resolve-BackendPython {
    $Candidates = @()

    if (-not [string]::IsNullOrWhiteSpace($env:VIRTUAL_ENV)) {
        $ActiveVirtualEnvPython = Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe'
        if (Test-Path -LiteralPath $ActiveVirtualEnvPython -PathType Leaf) {
            $Candidates += [pscustomobject]@{
                Executable = $ActiveVirtualEnvPython
                PrefixArguments = [string[]]@()
            }
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($env:CONDA_PREFIX)) {
        $ActiveCondaPython = Join-Path $env:CONDA_PREFIX 'python.exe'
        if (Test-Path -LiteralPath $ActiveCondaPython -PathType Leaf) {
            $Candidates += [pscustomobject]@{
                Executable = $ActiveCondaPython
                PrefixArguments = [string[]]@()
            }
        }
    }

    $ProjectVirtualEnvDirectories = @(
        (Join-Path $BackendPath '.venv'),
        (Join-Path $RepositoryPath '.venv'),
        (Join-Path (Join-Path $RepositoryPath 'demand-forecasting') '.venv')
    )
    foreach ($VirtualEnvDirectory in $ProjectVirtualEnvDirectories) {
        $ProjectPython = Join-Path $VirtualEnvDirectory 'Scripts\python.exe'
        if (Test-Path -LiteralPath $ProjectPython -PathType Leaf) {
            $Candidates += [pscustomobject]@{
                Executable = $ProjectPython
                PrefixArguments = [string[]]@()
            }
        }
    }

    $PythonLaunchers = @(
        Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
    )
    foreach ($PythonLauncher in $PythonLaunchers) {
        $Candidates += [pscustomobject]@{
            Executable = $PythonLauncher.Source
            PrefixArguments = [string[]]@('-3.14')
        }
    }

    $PathPythons = @(
        Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue
    )
    foreach ($PathPython in $PathPythons) {
        $Candidates += [pscustomobject]@{
            Executable = $PathPython.Source
            PrefixArguments = [string[]]@()
        }
    }

    foreach ($Candidate in $Candidates) {
        if (Test-PythonCandidate `
            -Executable $Candidate.Executable `
            -PrefixArguments $Candidate.PrefixArguments) {
            return $Candidate
        }
    }

    throw 'No suitable Python interpreter found. Python 3.14 with Alembic, SQLAlchemy, psycopg, and pydantic-settings is required.'
}

function Restore-ProcessDatabaseEnvironment {
    if ($DatabaseUrlWasDefined) {
        $env:DATABASE_URL = $OriginalDatabaseUrl
    }
    else {
        Remove-Item Env:\DATABASE_URL -ErrorAction SilentlyContinue
    }

    if ($TestDatabaseUrlWasDefined) {
        $env:TEST_DATABASE_URL = $OriginalTestDatabaseUrl
    }
    else {
        Remove-Item Env:\TEST_DATABASE_URL -ErrorAction SilentlyContinue
    }
}

try {
    if (-not (Test-Path -LiteralPath $BackendPath -PathType Container)) {
        throw 'Backend directory was not found; no database was contacted.'
    }

    $Python = Resolve-BackendPython

    $SecureUsername = Read-Host 'PostgreSQL username' -AsSecureString
    $SecurePassword = Read-Host 'PostgreSQL password' -AsSecureString
    if ($SecureUsername.Length -eq 0 -or $SecurePassword.Length -eq 0) {
        throw 'Username and password must not be empty; no database was contacted.'
    }

    $UsernamePointer = [IntPtr]::Zero
    $PasswordPointer = [IntPtr]::Zero
    try {
        $UsernamePointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureUsername)
        $PasswordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecurePassword)
        $Username = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($UsernamePointer)
        $Password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($PasswordPointer)
    }
    finally {
        if ($UsernamePointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($UsernamePointer)
        }
        if ($PasswordPointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($PasswordPointer)
        }
    }

    $EscapedUsername = [Uri]::EscapeDataString($Username)
    $EscapedPassword = [Uri]::EscapeDataString($Password)
    $env:DATABASE_URL = "postgresql+psycopg://${EscapedUsername}:${EscapedPassword}@localhost:5432/smart_inventory_test_db"

    $Username = $null
    $Password = $null
    $EscapedUsername = $null
    $EscapedPassword = $null

    Push-Location -LiteralPath $BackendPath
    $LocationPushed = $true

    $PythonScript = @'
import os
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.db.incremental_migration import (
    ColumnDefinition,
    ForeignKeyDefinition,
    IndexDefinition,
    MigrationSafetyError,
    TEST_DATABASE,
    validate_database_context,
    validate_post_migration_state,
    validate_pre_migration_state,
)


INDEX_NAMES = (
    "idx_inventory_movements_product_date",
    "idx_inventory_movements_user_id",
    "ix_products_category",
    "ix_products_category_id",
    "ix_products_supplier_id",
)

def read_indexes(connection):
    rows = connection.execute(
        text("""
            SELECT
                index_namespace.nspname AS index_schema,
                table_namespace.nspname AS table_schema,
                table_relation.relname AS table_name,
                index_relation.relname AS index_name,
                index_data.indisunique AS is_unique,
                index_data.indisvalid AS is_valid,
                index_data.indisready AS is_ready,
                index_data.indnatts AS column_count,
                index_data.indnkeyatts AS key_column_count,
                array_agg(attribute.attname ORDER BY index_key.ordinality)
                    AS column_names
            FROM pg_catalog.pg_class AS index_relation
            JOIN pg_catalog.pg_namespace AS index_namespace
              ON index_namespace.oid = index_relation.relnamespace
            JOIN pg_catalog.pg_index AS index_data
              ON index_data.indexrelid = index_relation.oid
            JOIN pg_catalog.pg_class AS table_relation
              ON table_relation.oid = index_data.indrelid
            JOIN pg_catalog.pg_namespace AS table_namespace
              ON table_namespace.oid = table_relation.relnamespace
            JOIN LATERAL unnest(index_data.indkey) WITH ORDINALITY
                AS index_key(attnum, ordinality) ON true
            JOIN pg_catalog.pg_attribute AS attribute
              ON attribute.attrelid = table_relation.oid
             AND attribute.attnum = index_key.attnum
            WHERE index_relation.relkind IN ('i', 'I')
              AND index_relation.relname IN (
                    :product_index,
                    :user_index,
                    :legacy_category_index,
                    :category_id_index,
                    :supplier_id_index
              )
            GROUP BY
                index_namespace.nspname,
                table_namespace.nspname,
                table_relation.relname,
                index_relation.relname,
                index_data.indisunique,
                index_data.indisvalid,
                index_data.indisready,
                index_data.indnatts,
                index_data.indnkeyatts
        """),
        {
            "product_index": INDEX_NAMES[0],
            "user_index": INDEX_NAMES[1],
            "legacy_category_index": INDEX_NAMES[2],
            "category_id_index": INDEX_NAMES[3],
            "supplier_id_index": INDEX_NAMES[4],
        },
    ).mappings().all()
    return [
        IndexDefinition(
            name=row["index_name"],
            schema=row["index_schema"],
            table_schema=row["table_schema"],
            table=row["table_name"],
            columns=tuple(row["column_names"]),
            unique=row["is_unique"],
            valid=row["is_valid"],
            ready=row["is_ready"],
            column_count=row["column_count"],
            key_column_count=row["key_column_count"],
        )
        for row in rows
    ]


def read_migration_columns(connection):
    rows = connection.execute(
        text("""
            SELECT table_name, column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND (
                    (table_name = 'categories' AND column_name IN ('is_active', 'updated_at'))
                 OR (table_name = 'suppliers' AND column_name = 'updated_at')
                 OR (table_name = 'products' AND column_name IN (
                        'category', 'category_id', 'supplier_id'
                    ))
              )
        """)
    ).mappings().all()
    return [
        ColumnDefinition(
            table=row["table_name"],
            name=row["column_name"],
            data_type=row["data_type"],
            nullable=row["is_nullable"] == "YES",
            default=row["column_default"],
        )
        for row in rows
    ]


def read_product_foreign_keys(connection):
    rows = connection.execute(
        text("""
            SELECT
                reference.constraint_name,
                reference.constraint_schema,
                key_column.table_name,
                key_column.column_name,
                referenced_column.table_schema AS referred_schema,
                referenced_column.table_name AS referred_table,
                referenced_column.column_name AS referred_column,
                reference.delete_rule
            FROM information_schema.referential_constraints AS reference
            JOIN information_schema.key_column_usage AS key_column
              ON key_column.constraint_catalog = reference.constraint_catalog
             AND key_column.constraint_schema = reference.constraint_schema
             AND key_column.constraint_name = reference.constraint_name
            JOIN information_schema.constraint_column_usage AS referenced_column
              ON referenced_column.constraint_catalog = reference.constraint_catalog
             AND referenced_column.constraint_schema = reference.constraint_schema
             AND referenced_column.constraint_name = reference.constraint_name
            WHERE reference.constraint_schema = 'public'
              AND reference.constraint_name IN (
                    'fk_products_category',
                    'fk_products_supplier'
              )
        """)
    ).mappings().all()
    return [
        ForeignKeyDefinition(
            name=row["constraint_name"],
            table_schema=row["constraint_schema"],
            table=row["table_name"],
            column=row["column_name"],
            referred_schema=row["referred_schema"],
            referred_table=row["referred_table"],
            referred_column=row["referred_column"],
            on_delete=row["delete_rule"],
        )
        for row in rows
    ]


def main() -> None:
    raw_url = os.environ.get("DATABASE_URL", "")
    if not raw_url:
        raise RuntimeError("DATABASE_URL is not set.")

    url = make_url(raw_url)
    if url.drivername != "postgresql+psycopg" or url.database != TEST_DATABASE:
        raise RuntimeError("DATABASE_URL does not target the required test database.")

    engine = create_engine(
        url,
        connect_args={"options": "-c default_transaction_read_only=on"},
        pool_pre_ping=True,
        hide_parameters=True,
        echo=False,
    )
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            database, active_schema, effective_schemas = connection.execute(
                text("SELECT current_database(), current_schema(), current_schemas(false)")
            ).one()
            validate_database_context(
                database,
                active_schema,
                effective_schemas,
            )

            version_table_exists = connection.scalar(
                text("SELECT to_regclass('public.alembic_version')")
            )
            revisions = (
                connection.execute(
                    text("SELECT version_num FROM public.alembic_version")
                ).scalars().all()
                if version_table_exists is not None
                else []
            )
            if sys.argv[1] == "preflight":
                existing_tables = connection.execute(
                    text("""
                        SELECT table_name
                        FROM information_schema.tables
                        WHERE table_schema = 'public'
                          AND table_type = 'BASE TABLE'
                    """)
                ).scalars().all()
                validate_pre_migration_state(
                    database,
                    active_schema,
                    effective_schemas,
                    revisions,
                    existing_tables,
                    read_migration_columns(connection),
                    read_indexes(connection),
                )
                print("Pre-migration validation passed.")
                return

            if sys.argv[1] != "postflight":
                raise RuntimeError("Unknown validation phase.")

            validate_post_migration_state(
                database,
                active_schema,
                effective_schemas,
                revisions,
                read_migration_columns(connection),
                read_indexes(connection),
                read_product_foreign_keys(connection),
            )
            print("Post-migration validation passed.")
    finally:
        engine.dispose()


try:
    main()
except MigrationSafetyError as exc:
    print("STOP: " + str(exc))
    sys.exit(1)
except Exception as exc:
    print("STOP: validation failed (" + type(exc).__name__ + ").")
    sys.exit(1)
'@

    $TempPythonScript = Join-Path `
        ([System.IO.Path]::GetTempPath()) `
        ([System.Guid]::NewGuid().ToString('N') + '.py')
    $Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($TempPythonScript, $PythonScript, $Utf8NoBom)

    $PythonPrefix = @()
    $PythonPrefix += $Python.PrefixArguments
    $ValidationArguments = @()
    $ValidationArguments += $PythonPrefix
    $ValidationArguments += @($TempPythonScript, 'preflight')
    $ValidationOutput = & $Python.Executable @ValidationArguments 2>$null
    $ValidationExitCode = $LASTEXITCODE
    if ($ValidationOutput) {
        $ValidationOutput | ForEach-Object { Write-Output $_ }
    }
    if ($ValidationExitCode -ne 0) {
        throw 'Pre-migration safety checks failed; no migration was run.'
    }

    $MigrationArguments = @()
    $MigrationArguments += $PythonPrefix
    $MigrationArguments += @('-m', 'alembic', 'upgrade', $MigrationTarget)
    & $Python.Executable @MigrationArguments *> $null
    if ($LASTEXITCODE -ne 0) {
        throw 'The verified incremental migration target failed; no recovery was attempted.'
    }

    $ValidationArguments = @()
    $ValidationArguments += $PythonPrefix
    $ValidationArguments += @($TempPythonScript, 'postflight')
    $ValidationOutput = & $Python.Executable @ValidationArguments 2>$null
    $ValidationExitCode = $LASTEXITCODE
    if ($ValidationOutput) {
        $ValidationOutput | ForEach-Object { Write-Output $_ }
    }
    if ($ValidationExitCode -ne 0) {
        throw 'Post-migration verification failed; no recovery was attempted.'
    }

    Write-Output 'Incremental migration succeeded and was verified.'
}
finally {
    try {
        if ($TempPythonScript -and (Test-Path -LiteralPath $TempPythonScript)) {
            try {
                Remove-Item -LiteralPath $TempPythonScript -Force -ErrorAction Stop
            }
            catch {
                Write-Warning 'Could not delete the temporary validation script; remove it manually.'
            }
        }

        if ($LocationPushed) {
            Pop-Location
        }
    }
    finally {
        Restore-ProcessDatabaseEnvironment
        $Username = $null
        $Password = $null
        $EscapedUsername = $null
        $EscapedPassword = $null
        $PythonScript = $null

        if ($SecureUsername) {
            $SecureUsername.Dispose()
        }
        if ($SecurePassword) {
            $SecurePassword.Dispose()
        }
    }
}
