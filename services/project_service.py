import logging
import time

import zeep

from zeep import Client
from zeep.transports import Transport

from config import config
from services.wsse_service import WSSEService

logger = logging.getLogger(__name__)


class ProjectService:
    """
    Service for updating projects using ProjectStoreSvc
    """

    def __init__(self, session, token, auth_service=None):

        self.session = session

        self.token = token

        self.auth_service = auth_service

        self.project_wsdl = config["PROJECT"]["PROJECT_WSDL"]
        self.project_wsse_user = config["PROJECT"]["PROJECT_WSSE_USER"]

    def retry_soap_call(
        self,
        soap_function,
        *args,
        retries=3,
        delay=5,
        **kwargs
    ):
        """
        Retry SOAP call with exponential backoff
        """

        last_exception = None
        function_name = getattr(soap_function, '__name__', 'SOAP call')

        for attempt in range(1, retries + 1):

            try:

                logger.info(
                    f"SOAP attempt {attempt}/{retries} for {function_name}"
                )

                result = soap_function(*args, **kwargs)
                
                if attempt > 1:
                    logger.info(
                        f"SOAP call succeeded on attempt {attempt} "
                        f"after {attempt-1} retries"
                    )

                return result

            except Exception as e:

                last_exception = e

                error_message = str(e)
                error_type = type(e).__name__

                # Classify error for better logging
                if "Unauthorized" in error_message or "Security token" in error_message:
                    error_category = "AUTHENTICATION_ERROR"
                elif "Fault" in error_type:
                    error_category = "SOAP_FAULT"
                elif "Connection" in error_message or "timeout" in error_message.lower():
                    error_category = "NETWORK_ERROR"
                else:
                    error_category = "UNKNOWN_ERROR"

                logger.warning(
                    f"SOAP attempt {attempt}/{retries} failed: "
                    f"Category={error_category}, "
                    f"Type={error_type}, "
                    f"Message={error_message[:200]}"
                )

                # Detect token/session expiry and refresh
                if error_category == "AUTHENTICATION_ERROR":

                    logger.warning(
                        "SOAP token/session may have expired - refreshing..."
                    )
                    
                    # Refresh token if auth_service is available
                    if self.auth_service and attempt < retries:
                        old_token_prefix = self.token[:10] if self.token else "None"
                        self.token, self.session = self.auth_service.get_valid_session(force_refresh=True)
                        new_token_prefix = self.token[:10] if self.token else "None"
                        logger.info(
                            f"Token refreshed: {old_token_prefix}... -> {new_token_prefix}... "
                            f"(attempt {attempt+1} will use fresh token)"
                        )

                if attempt < retries:

                    logger.info(
                        f"Retrying in {delay} seconds..."
                    )

                    time.sleep(delay)

        logger.error(
            f"SOAP call failed after {retries} attempts. "
            f"Final error: {error_type}: {str(last_exception)[:200]}"
        )

        raise last_exception

    def _make_update_project_call(self, client, payload):
        """
        Make the actual SOAP call with fresh headers.
        Called by retry mechanism to ensure fresh tokens on each attempt.
        
        Args:
            client: Zeep SOAP client
            payload: Project update payload dictionary
            
        Returns:
            SOAP response object
        """
        # Create fresh WSSE header with current token
        wsse_header = WSSEService.create_wsse_header(
            self.project_wsse_user,
            self.token  # Uses current self.token value (may be refreshed)
        )
        
        # Make SOAP call with fresh header
        return client.service.updateProject(
            **payload,
            _soapheaders=[wsse_header]
        )

    def update_project(
        self,
        project_id,
        action="Provide",
        characteristic_name="LastCompleteNotification",
        characteristic_value="Y"
    ):
        """
        Update Project using ProjectStoreSvc WSDL
        
        Args:
            project_id: Project ID (e.g., "Project12496794")
            action: Action type (default: "Provide")
            characteristic_name: Characteristic name 
                               (default: "LastCompleteNotification")
            characteristic_value: Characteristic value (default: "Y")
            
        Returns:
            SOAP response object
        """

        logger.info(
            f"Updating project: {project_id}, "
            f"Action: {action}, "
            f"{characteristic_name}={characteristic_value}"
        )

        try:

            transport = Transport(session=self.session)

            client = Client(
                wsdl=self.project_wsdl,
                transport=transport
            )

            logger.info(
                f"Preparing SOAP request for {project_id}"
            )

            # Verify existing project (optional - skip if fails)
            try:
                # Create temp header for verification
                temp_wsse_header = WSSEService.create_wsse_header(
                    self.project_wsse_user,
                    self.token
                )
                
                get_payload = {
                    'getProjectRequest': {
                        'projectID': project_id
                    }
                }

                existing_project = client.service.getProject(
                    **get_payload,
                    _soapheaders=[temp_wsse_header]
                )

                logger.info(
                    f"Current project status: "
                    f"{getattr(existing_project, 'status', 'UNKNOWN')}"
                )

            except Exception as e:

                logger.warning(
                    f"Could not fetch current project status: {e}"
                )

            # Build the request payload
            payload = {
                'updateProjectRequest': {
                    'project': {
                        'ID': project_id,
                        'action': action,
                        'characteristics': {
                            'Characteristics': [
                                {
                                    'name': characteristic_name,
                                    'value': characteristic_value
                                }
                            ]
                        }
                    }
                }
            }

            # Call with retry - headers regenerated on each attempt with fresh token
            response = self.retry_soap_call(
                self._make_update_project_call,
                client,
                payload
            )

            logger.info(
                f"Update successful for project {project_id}"
            )

            # Verify updated project (optional - skip if fails)
            try:
                # Create temp header for verification
                temp_wsse_header = WSSEService.create_wsse_header(
                    self.project_wsse_user,
                    self.token
                )
                
                verify_payload = {
                    'getProjectRequest': {
                        'projectID': project_id
                    }
                }

                verified_project = client.service.getProject(
                    **verify_payload,
                    _soapheaders=[temp_wsse_header]
                )

                verified_status = getattr(
                    verified_project,
                    "status",
                    "UNKNOWN"
                )

                logger.info(
                    f"Verified updated status: {verified_status}"
                )

            except Exception as e:

                logger.warning(
                    f"Could not verify updated project status: {e}"
                )

            return response

        except zeep.exceptions.Fault as fault:

            logger.error(
                f"SOAP Fault for project update: "
                f"ProjectID={project_id}, "
                f"Action={action}, "
                f"FaultCode={fault.code}, "
                f"FaultMessage={fault.message}, "
                f"FaultDetail={getattr(fault, 'detail', 'N/A')}"
            )

            raise

        except Exception as e:

            logger.exception(
                f"Unexpected error updating project: "
                f"Type={type(e).__name__}, "
                f"Message={str(e)[:200]}, "
                f"ProjectID={project_id}"
            )

            raise
