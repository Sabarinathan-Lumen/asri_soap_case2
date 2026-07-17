import argparse
import logging
import os
import sys

from services.auth_service import AuthService
from services.database_service import DatabaseService
from services.project_service import ProjectService
from services.resource_service import ResourceService

# Ensure the logs directory exists using os.path for platform independence
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "update_resource.log")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]

)

# SOAP debug logs
logging.getLogger("zeep").setLevel(logging.DEBUG)

logging.getLogger(
    "zeep.transports"
).setLevel(logging.DEBUG)

logger = logging.getLogger(__name__)


def main():
    """
    Main entry point for Update Project and Resource automation
    """
    
    # Parse command line arguments
    parser = argparse.ArgumentParser(
        description="Update Project and Resource Automation"
    )
    parser.add_argument(
        "--clear-cache",
        action="store_true",
        help="Clear token cache and force fresh login"
    )
    args = parser.parse_args()

    logger.info("Starting Update Project and Resource Automation")

    auth_service = AuthService()
    
    # Clear cache if requested
    if args.clear_cache:
        logger.info("Force refresh requested")
        auth_service.clear_cache()

    token, session = auth_service.get_valid_session()

    db_service = DatabaseService()

    projects = db_service.fetch_projects()

    if projects.empty:
        logger.warning("No projects found for update")
        return

    project_service = ProjectService(session, token, auth_service)
    resource_service = ResourceService(session, token, auth_service)

    # Business metrics tracking
    success_count = 0
    failure_count = 0
    project_update_failures = 0
    resource_update_failures = 0
    auth_failures = 0
    soap_faults = 0

    for _, row in projects.iterrows():

        try:

            project_id_str = row["PROJECT_OBJID_STR"]
            project_name = row["PROJECT_NAME"]
            order_number = row["ORDER_NUMBER"]

            logger.info(
                f"Processing Project={project_id_str}, "
                f"Name={project_name}, "
                f"Order={order_number}"
            )

            # Step 1: Update Project
            try:
                project_response = project_service.update_project(
                    project_id=project_id_str,
                    action="Provide",
                    characteristic_name="LastCompleteNotification",
                    characteristic_value="Y"
                )

                logger.info(
                    f"Project update successful: {project_id_str}"
                )

            except Exception as e:
                logger.exception(
                    f"Failed to update project {project_id_str}: {e}"
                )
                project_update_failures += 1
                if "token" in str(e).lower() or "unauthorized" in str(e).lower():
                    auth_failures += 1
                if "Fault" in type(e).__name__:
                    soap_faults += 1
                continue

            # Step 2: Update Resource
            try:
                parent_project_name = str(order_number)
                service_order_id = row["OFFNET_PROVIDER"]  # Use OFFNET_PROVIDER from database
                order_action = row["ACTION"]  # Use ACTION from database

                resource_response = resource_service.update_resource_by_project(
                    project_ids=[project_id_str],  # Pass the Project ID
                    parent_project_name=parent_project_name,
                    service_order_id=service_order_id,
                    order_action=order_action  # Use the actual action from DB
                )

                logger.info(
                    f"Resource update successful: {parent_project_name}"
                )

            except Exception as e:
                logger.exception(
                    f"Failed to update resource for "
                    f"{parent_project_name}: {e}"
                )
                resource_update_failures += 1
                if "token" in str(e).lower() or "unauthorized" in str(e).lower():
                    auth_failures += 1
                if "Fault" in type(e).__name__:
                    soap_faults += 1
                continue

            logger.info(
                f"Successfully processed project {project_id_str}"
            )
            success_count += 1

        except Exception as e:
            logger.exception(
                f"Failed processing project "
                f"{row.get('PROJECT_OBJID_STR', 'UNKNOWN')}: {e}"
            )
            failure_count += 1

    # Log business metrics summary
    total_projects = len(projects)
    logger.info(
        f"\n{'='*60}\n"
        f"PROCESSING SUMMARY\n"
        f"{'='*60}\n"
        f"Total Projects: {total_projects}\n"
        f"Successfully Processed: {success_count}\n"
        f"Failed: {failure_count}\n"
        f"  - Project Update Failures: {project_update_failures}\n"
        f"  - Resource Update Failures: {resource_update_failures}\n"
        f"  - Authentication Failures: {auth_failures}\n"
        f"  - SOAP Faults: {soap_faults}\n"
        f"Success Rate: {(success_count/total_projects*100) if total_projects > 0 else 0:.1f}%\n"
        f"{'='*60}"
    )

    logger.info("Processing completed")


if __name__ == "__main__":
    main()
