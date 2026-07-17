// Grounding with Bing Search resource + Foundry project connection
// Deployed at resource-group scope.

@description('Name of the existing Azure AI Services (Foundry) account.')
param foundryAccountName string = 'GenysisAgent'

@description('Name of the existing Foundry project.')
param projectName string = 'GenysisAgent-default-proj'

@description('Name for the Grounding with Bing resource.')
param bingName string = 'genysis-bing-grounding'

@description('Name of the project connection to the Bing resource.')
param connectionName string = 'bing-grounding'

resource bing 'Microsoft.Bing/accounts@2020-06-10' = {
  name: bingName
  location: 'global'
  kind: 'Bing.Grounding'
  sku: {
    name: 'G1'
  }
}

resource foundry 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' existing = {
  name: foundryAccountName
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-04-01-preview' existing = {
  parent: foundry
  name: projectName
}

resource bingConnection 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = {
  parent: project
  name: connectionName
  properties: {
    category: 'GroundingWithBingSearch'
    target: 'https://api.bing.microsoft.com/'
    authType: 'ApiKey'
    isSharedToAll: true
    credentials: {
      key: bing.listKeys().key1
    }
    metadata: {
      ApiType: 'Azure'
      ResourceId: bing.id
      location: 'global'
    }
  }
}

output bingResourceId string = bing.id
output connectionName string = bingConnection.name
