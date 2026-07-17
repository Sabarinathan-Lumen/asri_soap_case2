"""
Check the exact field names for updateResourceByProject
"""
import zeep
from zeep import Client
from zeep.transports import Transport
from requests import Session

try:
    session = Session()
    transport = Transport(session=session)
    client = Client(wsdl="http://amd-armprod.level3.com:80/arm-odo-webservice/services/ODOServices.wsdl", transport=transport)
    
    # Get the input type for updateResourceByProject
    service = list(client.wsdl.services.values())[0]
    port = list(service.ports.values())[0]
    operation = port.binding._operations['updateResourceByProject']
    
    print("Input signature for updateResourceByProject:")
    print("="*60)
    print(operation.input.signature(as_output=True))
    
    # Try to get the type definition
    print("\nTrying to get type details...")
    input_msg = operation.input.body.type
    print(f"Input type: {input_msg}")
    
    # Create an empty instance to see field names
    print("\nField names (creating empty instance):")
    factory = client.type_factory('ns0')  # ns0 is usually the target namespace
    try:
        request_type = factory.UpdateResourceByProjectRequestType()
        print(f"Request structure: {request_type}")
        print(f"\nType: {type(request_type)}")
        print(f"Dir: {[attr for attr in dir(request_type) if not attr.startswith('_')]}")
    except Exception as e:
        print(f"Could not create instance: {e}")
        
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
