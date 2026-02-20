Our goal:

We're tasked with understanding how a customer is using us today. We met with stakeholders and they were concerned that they don't have the coverage they're looking for. 

The customer has public resources across the globe that need to be monitored by Checkly. 

Their goal is a 5 minute mean time to discovery for their APIs and running from each country where there are customers. This likely points to 2 minute frequencies and running from all public locations in North America, EU & throughout SE Asia.  

Their developer portals should be similarly available but likely with a 10 minute MttD and less stringent requirements around.


Our data:
Right now the data coming back are entries of deployed checks in checkly accounts. the accounts are separated in 2 CSV files. 

GROUP settings override Check settings; runparellel, and locations are the only settings that we're concerned with here. 

Check frequencies are determined by the check itself, if there is NOT a group setting for a check then the check setting takes precedent. 

Our approach:
We want to create logic that reviews the entries in the CSV and determines number of locations, whether the check is running in parallel and whether the check aligns with a 5 minute MTTD aka 2 minute frequencies.

A check requires review if it doesn't meet criteria. 

Criteria is 5 minute MttD
Is not running in parallel
Running in all major public locations globally


We want after running this logic for each check is the following; 
* requires review - true or false?
* meets 5 MttD - true or false?
* potential MttD based on frequency - NUMBER
* group setting override - true or false?
* parallel - true or false?
* number of locations in general
* list of locations in NA
* number of North America locations
* list of locations in SA
* number of South America locations
* list of locations in EU
* number of EU locations
* list of locations in asia
* number of SE asia locations


Public locations available in Checkly to run synthetics from:

Americas	Europe/Middle East/Africa	Asia Pacific
North Virginia (us-east-1)	Ireland (eu-west-1)	Singapore (ap-southeast-1)
Ohio (us-east-2)	Frankfurt (eu-central-1)	Tokyo (ap-northeast-1)
North California (us-west-1)	London (eu-west-2)	Osaka (ap-northeast-3)
Oregon (us-west-2)	Paris (eu-west-3)	Hong Kong (ap-east-1)
Montreal (ca-central-1)	Stockholm (eu-north-1)	Sydney (ap-southeast-2)
São Paulo (sa-east-1)	Milan (eu-south-1)	Seoul (ap-northeast-2)
Bahrain (me-south-1)	Mumbai (ap-south-1)
Cape Town (af-south-1)	Jakarta (ap-southeast-3)