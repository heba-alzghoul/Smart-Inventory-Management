$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
    throw 'Run this migration script from its saved repository location.'
}
$RepositoryPath = $PSScriptRoot
$BackendPath = Join-Path $RepositoryPath 'backend'
$LocationPushed = $false
$TempPythonScript = $null
$SecureUsername = $null
$SecurePassword = $null
$Username = $null
$Password = $null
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

    $RepositoryPath = Split-Path -Parent $BackendPath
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

    throw 'No suitable Python interpreter found. Python 3.14 with Alembic, SQLAlchemy, psycopg, and pydantic-settings is required. Activate the backend environment or install its dependencies.'
}

function Restore-ProcessDatabaseEnvironment {
    param(
        [bool]$DatabaseUrlWasDefined,
        [AllowNull()]
        [string]$OriginalDatabaseUrl,
        [bool]$TestDatabaseUrlWasDefined,
        [AllowNull()]
        [string]$OriginalTestDatabaseUrl
    )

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
    $env:TEST_DATABASE_URL = "postgresql+psycopg://${EscapedUsername}:${EscapedPassword}@localhost:5432/smart_inventory_test_db"
    $env:DATABASE_URL = $env:TEST_DATABASE_URL

    $Username = $null
    $Password = $null
    $EscapedUsername = $null
    $EscapedPassword = $null

    Push-Location -LiteralPath $BackendPath
    $LocationPushed = $true

    $PythonScript = @'
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "tests"))

try:
    from postgres_test_config import (
        POSTGRES_TEST_DATABASE,
        get_postgres_test_database_url,
    )

    test_url = get_postgres_test_database_url()
except Exception as exc:
    print(
        "STOP: TEST_DATABASE_URL validation failed ("
        + type(exc).__name__
        + "); no database was contacted."
    )
    sys.exit(1)

if (
    test_url.drivername != "postgresql+psycopg"
    or test_url.database != "smart_inventory_test_db"
):
    print("STOP: URL driver or database did not match; no database was contacted.")
    sys.exit(1)

# Pass only the validated test URL to Alembic. Do not use any other URL.
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

from sqlalchemy import create_engine, text

engine = create_engine(
    test_url,
    pool_pre_ping=True,
    hide_parameters=True,
    echo=False,
)

try:
    try:
        with engine.connect() as connection:
            current_database = connection.scalar(
                text("SELECT current_database()")
            )
            current_schema = connection.scalar(
                text("SELECT current_schema()")
            )
            effective_schemas = connection.scalar(
                text("SELECT current_schemas(false)")
            )
            public_tables = set(
                connection.execute(
                    text("""
                        SELECT table_name
                        FROM information_schema.tables
                        WHERE table_schema = 'public'
                          AND table_type = 'BASE TABLE'
                    """)
                ).scalars()
            )
            alembic_relation = connection.scalar(
                text("SELECT to_regclass('public.alembic_version')")
            )
            effective_alembic_relation = connection.scalar(
                text("SELECT to_regclass('alembic_version')")
            )
    except Exception as exc:
        print(
            "STOP: database preflight failed ("
            + type(exc).__name__
            + "); connection details suppressed; no migration was run."
        )
        sys.exit(1)

    if current_database != POSTGRES_TEST_DATABASE:
        print("STOP: PostgreSQL reported an unexpected database; no migration was run.")
        sys.exit(1)

    if current_schema != "public":
        print("STOP: active schema is not public; no migration was run.")
        sys.exit(1)

    if effective_schemas != ["public"]:
        print(
            "STOP: effective PostgreSQL search_path includes schemas other than "
            "public; no migration was run."
        )
        sys.exit(1)

    if effective_alembic_relation != alembic_relation:
        print(
            "STOP: Alembic revision lookup resolves outside the public schema; "
            "no migration was run."
        )
        sys.exit(1)

    if public_tables or alembic_relation is not None:
        print(
            "STOP: public schema is not empty or Alembic state already exists; "
            "no migration was run."
        )
        sys.exit(1)

    print("PostgreSQL database verified: " + current_database)
    print("Empty-schema preflight: PASSED.")

    # env.py normally loads backend/.env through Settings. Disable dotenv loading
    # in-memory so Alembic reads process variables only.
    import app.core.config as core_config
    core_config.get_settings = lambda: core_config.Settings(_env_file=None)

    from alembic import command
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import inspect
    from app.db.incremental_migration import LATEST_REVISION

    alembic_config = Config("alembic.ini")

    try:
        command.upgrade(alembic_config, "head")
    except Exception as exc:
        print(
            "FAIL: alembic upgrade head failed ("
            + type(exc).__name__
            + "); details suppressed; no recovery attempted."
        )
        sys.exit(1)

    expected_legacy_tables = {
        "roles",
        "categories",
        "suppliers",
        "users",
        "products",
        "external_integrations",
        "integration_events",
        "sales_orders",
        "sales_order_items",
        "purchase_orders",
        "purchase_order_items",
        "inventory_movements",
        "stock_alerts",
    }
    expected_internal_tables = {
        "internal_sales_orders",
        "internal_sales_order_items",
    }
    expected_tables = expected_legacy_tables | expected_internal_tables

    try:
        with engine.connect() as connection:
            verified_database = connection.scalar(
                text("SELECT current_database()")
            )
            inspector = inspect(connection)
            public_tables_after = set(inspector.get_table_names(schema="public"))
            application_tables = public_tables_after - {"alembic_version"}
            current_revision = MigrationContext.configure(
                connection
            ).get_current_revision()

            if verified_database != POSTGRES_TEST_DATABASE:
                raise RuntimeError("database verification failed")
            if application_tables != expected_tables:
                raise RuntimeError("expected table verification failed")
            if "alembic_version" not in public_tables_after:
                raise RuntimeError("Alembic revision table is missing")
            if current_revision != LATEST_REVISION:
                raise RuntimeError("Alembic revision verification failed")

            users_columns = {
                column["name"]
                for column in inspector.get_columns("users", schema="public")
            }
            products_columns = {
                column["name"]: column
                for column in inspector.get_columns("products", schema="public")
            }
            categories_columns = {
                column["name"]: column
                for column in inspector.get_columns("categories", schema="public")
            }
            suppliers_columns = {
                column["name"]: column
                for column in inspector.get_columns("suppliers", schema="public")
            }
            movement_columns = {
                column["name"]: column
                for column in inspector.get_columns(
                    "inventory_movements",
                    schema="public",
                )
            }

            if not {"username", "role", "hashed_password"}.issubset(users_columns):
                raise RuntimeError("users migration verification failed")
            if not {
                "category",
                "category_id",
                "supplier_id",
                "quantity_on_hand",
                "minimum_stock_level",
                "qr_token",
            }.issubset(products_columns):
                raise RuntimeError("products migration verification failed")
            if (
                products_columns["category"]["nullable"]
                or products_columns["category_id"]["nullable"]
                or not products_columns["supplier_id"]["nullable"]
            ):
                raise RuntimeError("product relationship column verification failed")
            if not {"is_active", "updated_at"}.issubset(categories_columns):
                raise RuntimeError(
                    "categories managed-fields migration verification failed"
                )
            if "updated_at" not in suppliers_columns:
                raise RuntimeError(
                    "suppliers managed-fields migration verification failed"
                )
            if not {
                "sales_order_id",
                "quantity_before",
                "quantity_after",
            }.issubset(movement_columns):
                raise RuntimeError(
                    "inventory movement audit-column verification failed"
                )
            if any(
                not movement_columns[column_name]["nullable"]
                for column_name in (
                    "sales_order_id",
                    "quantity_before",
                    "quantity_after",
                )
            ):
                raise RuntimeError(
                    "inventory movement legacy-nullability verification failed"
                )

            if (
                str(categories_columns["is_active"]["type"]).lower() != "boolean"
                or categories_columns["is_active"]["nullable"]
                or (categories_columns["is_active"]["default"] or "").lower()
                not in {"true", "true::boolean", "true::bool"}
            ):
                raise RuntimeError("categories.is_active definition verification failed")
            for table_name, column in (
                ("categories", categories_columns["updated_at"]),
                ("suppliers", suppliers_columns["updated_at"]),
            ):
                if (
                    str(column["type"]).lower() != "timestamp"
                    or getattr(column["type"], "timezone", None) is not False
                    or column["nullable"]
                    or "current_timestamp"
                    not in (column["default"] or "").lower()
                ):
                    raise RuntimeError(
                        table_name + ".updated_at definition verification failed"
                    )

            category_unique_constraints = {
                constraint["name"]: constraint["column_names"]
                for constraint in inspector.get_unique_constraints(
                    "categories",
                    schema="public",
                )
            }
            if category_unique_constraints.get("categories_name_key") != ["name"]:
                raise RuntimeError("category uniqueness verification failed")

            product_indexes = {
                index["name"]: index
                for index in inspector.get_indexes("products", schema="public")
            }
            for index_name, column_name in (
                ("ix_products_category_id", "category_id"),
                ("ix_products_supplier_id", "supplier_id"),
            ):
                index = product_indexes.get(index_name)
                if (
                    index is None
                    or index["column_names"] != [column_name]
                    or index["unique"]
                ):
                    raise RuntimeError(
                        index_name + " verification failed"
                    )

            product_foreign_keys = {
                foreign_key["name"]: foreign_key
                for foreign_key in inspector.get_foreign_keys(
                    "products",
                    schema="public",
                )
            }
            for constraint_name, column_name, table_name in (
                ("fk_products_category", "category_id", "categories"),
                ("fk_products_supplier", "supplier_id", "suppliers"),
            ):
                foreign_key = product_foreign_keys.get(constraint_name)
                if (
                    foreign_key is None
                    or foreign_key["constrained_columns"] != [column_name]
                    or foreign_key["referred_table"] != table_name
                    or foreign_key["referred_columns"] != ["id"]
                    or foreign_key["options"].get("ondelete") != "RESTRICT"
                ):
                    raise RuntimeError(
                        constraint_name + " verification failed"
                    )

            movement_indexes = {
                index["name"]: index
                for index in inspector.get_indexes(
                    "inventory_movements",
                    schema="public",
                )
            }
            for index_name, column_names in (
                (
                    "idx_inventory_movements_type_date",
                    ["movement_type", "created_at"],
                ),
                ("idx_inventory_movements_sales_order_id", ["sales_order_id"]),
            ):
                index = movement_indexes.get(index_name)
                if (
                    index is None
                    or index["column_names"] != column_names
                    or index["unique"]
                ):
                    raise RuntimeError(index_name + " verification failed")

            unique_order_product = movement_indexes.get(
                "uq_inventory_movements_sales_order_product"
            )
            if (
                unique_order_product is None
                or unique_order_product["column_names"]
                != ["sales_order_id", "product_id"]
                or not unique_order_product["unique"]
                or "sales_order_id IS NOT NULL"
                not in str(
                    unique_order_product.get("dialect_options", {}).get(
                        "postgresql_where",
                        "",
                    )
                )
            ):
                raise RuntimeError(
                    "sales-order movement uniqueness verification failed"
                )

            movement_foreign_keys = {
                foreign_key["name"]: foreign_key
                for foreign_key in inspector.get_foreign_keys(
                    "inventory_movements",
                    schema="public",
                )
            }
            sales_order_foreign_key = movement_foreign_keys.get(
                "fk_inventory_movements_sales_order"
            )
            if (
                sales_order_foreign_key is None
                or sales_order_foreign_key["constrained_columns"]
                != ["sales_order_id"]
                or sales_order_foreign_key["referred_table"]
                != "internal_sales_orders"
                or sales_order_foreign_key["referred_columns"] != ["id"]
                or sales_order_foreign_key["options"].get("ondelete")
                != "RESTRICT"
            ):
                raise RuntimeError(
                    "sales-order movement foreign key verification failed"
                )

            movement_checks = {
                constraint["name"]
                for constraint in inspector.get_check_constraints(
                    "inventory_movements",
                    schema="public",
                )
            }
            if not {
                "chk_movement_type",
                "ck_inventory_movements_snapshot_pair",
                "ck_inventory_movements_snapshot_delta",
                "ck_inventory_movements_adjustment_reason",
                "ck_inventory_movements_sales_order_type",
            }.issubset(movement_checks):
                raise RuntimeError(
                    "inventory movement constraint verification failed"
                )

    except Exception as exc:
        print(
            "FAIL: post-migration verification failed ("
            + type(exc).__name__
            + "); no destructive recovery attempted."
        )
        sys.exit(1)

    print("alembic upgrade head: SUCCEEDED")
    print("Current Alembic revision: " + current_revision)
    print("Legacy tables: 13 verified.")
    print("Internal sales-order tables: 2 verified.")
    print("Inventory movement audit columns, constraints, indexes, and sales-order foreign key: verified.")
    print("Development database targeted: NO.")

finally:
    engine.dispose()
'@

    $TempPythonScript = Join-Path `
    ([System.IO.Path]::GetTempPath()) `
    ([System.Guid]::NewGuid().ToString('N') + '.py')

    $Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($TempPythonScript, $PythonScript, $Utf8NoBom)

    $Python = Resolve-BackendPython
    $PythonArguments = @()
    $PythonArguments += $Python.PrefixArguments
    $PythonArguments += $TempPythonScript
    & $Python.Executable @PythonArguments

    if ($LASTEXITCODE -ne 0) {
        throw 'Migration/preflight script failed. No destructive recovery was attempted.'
    }
}
finally {
    try {
        if ($TempPythonScript -and (Test-Path -LiteralPath $TempPythonScript)) {
            try {
                Remove-Item -LiteralPath $TempPythonScript -Force -ErrorAction Stop
            }
            catch {
                Write-Warning 'Could not delete the temporary Python script; remove it manually.'
            }
        }

        if ($LocationPushed) {
            Pop-Location
        }
    }
    finally {
        Restore-ProcessDatabaseEnvironment `
            -DatabaseUrlWasDefined $DatabaseUrlWasDefined `
            -OriginalDatabaseUrl $OriginalDatabaseUrl `
            -TestDatabaseUrlWasDefined $TestDatabaseUrlWasDefined `
            -OriginalTestDatabaseUrl $OriginalTestDatabaseUrl

        $Username = $null
        $Password = $null
        $PythonScript = $null

        if ($SecureUsername) {
            $SecureUsername.Dispose()
        }
        if ($SecurePassword) {
            $SecurePassword.Dispose()
        }
    }
}
