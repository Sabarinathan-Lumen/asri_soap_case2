import logging
import time

import zeep

from zeep import Client
from zeep.transports import Transport
from zeep.plugins import HistoryPlugin
from requests import Session
from lxml import etree

from config import config
from services.wsse_service import WSSEService

logger = logging.getLogger(__name__)


class ResourceService:
    """
    Service for updating resources using ARM ODO WSDL
    """

    def __init__(self, session, token, auth_service=None):

        self.session = session

        self.token = token  # LoginService token used as WSSE password

        self.auth_service = auth_service

        self.resource_wsdl = config["RESOURCE"]["RESOURCE_WSDL"]
        self.resource_wsse_user = config["RESOURCE"]["RESOURCE_WSSE_USER"]
        # Note: WSSE password comes from LoginService token (self.token) - auto-refreshes
        # RESOURCE_ID is a static service identifier (environment-specific)
        # Cannot be dynamically generated - obtained from ARM ODO administrators
        self.resource_id = config["RESOURCE"]["RESOURCE_ID"]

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

    def _make_update_resource_call(self, client, payload, history):
        """
        Make the actual SOAP call with fresh headers.
        Called by retry mechanism to ensure fresh tokens on each attempt.
        
        Args:
            client: Zeep SOAP client
            payload: Dictionary containing request data
            history: HistoryPlugin for capturing SOAP messages
            
        Returns:
            SOAP response object
        """
        # Create fresh WSSE header with current token
        wsse_header = WSSEService.create_wsse_header(
            self.resource_wsse_user,
            self.token,  # Uses current self.token value (may be refreshed)
            must_understand=False
        )
        
        # Create request header with resource identifier
        request_header = WSSEService.create_request_header(
            self.resource_id
        )
        
        # Build request using factory for proper typing
        factory = client.type_factory('ns0')
        request_obj = factory.UpdateResourceByProjectRequestType(
            projectIDs=payload['projectIDs'],  # REQUIRED field
            parentProjectName=payload['parentProjectName'],
            serviceOrderId=payload['serviceOrderId'],
            orderAction=payload['orderAction']
        )
        
        # Make SOAP call with fresh headers  
        return client.service.updateResourceByProject(
            request=request_obj,
            _soapheaders=[wsse_header, request_header]
        )

    def update_resource_by_project(
        self,
        project_ids,
        parent_project_name,
        service_order_id,
        order_action="CREATE"
    ):
        """
        Update Resource by Project using ARM ODO WSDL
        
        Args:
            project_ids: List of project IDs (e.g., ["Project14298910"])
            parent_project_name: Parent project name (e.g., "554723035")
            service_order_id: Service order ID 
                            (e.g., "6036508_554723035_Offnet Service Design_1_1")
            order_action: Order action (e.g., "PROVIDE", "MODIFY")
            
        Returns:
            SOAP response object
        """

        logger.info(
            f"Updating resource: ProjectIDs={project_ids}, "
            f"ParentProject={parent_project_name}, "
            f"ServiceOrder={service_order_id}, "
            f"Action={order_action}"
        )

        try:

            # Reuse authenticated session with history plugin
            transport = Transport(session=self.session)
            history = HistoryPlugin()

            client = Client(
                wsdl=self.resource_wsdl,
                transport=transport,
                plugins=[history]
            )

            logger.info(
                f"Preparing SOAP request for {parent_project_name}"
            )

            # Build the request payload - pass simple dict to _make_update_resource_call
            # The _make_update_resource_call method will use factory to create proper type
            payload = {
                'projectIDs': project_ids,  # REQUIRED: min_occurs=1
                'parentProjectName': parent_project_name,
                'serviceOrderId': service_order_id,
                'orderAction': order_action
            }

            # Call with retry - headers regenerated on each attempt with fresh token
            response = self.retry_soap_call(
                self._make_update_resource_call,
                client,
                payload,
                history
            )

            logger.info(
                f"Update successful for resource {parent_project_name}"
            )

            # Log the raw SOAP request/response for debugging
            if history.last_sent:
                logger.debug(
                    f"Last SOAP Request: "
                    f"{etree.tostring(history.last_sent['envelope'], pretty_print=True).decode()}"
                )

            if history.last_received:
                logger.debug(
                    f"Last SOAP Response: "
                    f"{etree.tostring(history.last_received['envelope'], pretty_print=True).decode()}"
                )

            return response

        except zeep.exceptions.Fault as fault:

            logger.error(
                f"SOAP Fault for resource update: "
                f"Project={parent_project_name}, "
                f"ServiceOrder={service_order_id}, "
                f"FaultCode={fault.code}, "
                f"FaultMessage={fault.message}, "
                f"FaultDetail={getattr(fault, 'detail', 'N/A')}"
            )

            raise

        except Exception as e:

            logger.exception(
                f"Unexpected error updating resource: "
                f"Type={type(e).__name__}, "
                f"Message={str(e)[:200]}, "
                f"Project={parent_project_name}, "
                f"ServiceOrder={service_order_id}"
            )

            raise
