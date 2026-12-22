// Resource-group scope. No compute, registry, database server or public blobs.
// Deploy ONLY to a personal subscription after reviewing cost and source terms.
targetScope = 'resourceGroup'

@description('Globally unique lowercase name, 3-24 alphanumeric characters.')
@minLength(3)
@maxLength(24)
param storageAccountName string

param location string = resourceGroup().location

@description('GitHub owner/repository. Only the main branch can assume the identity.')
param githubRepository string = 'joakofg7/football-data-platform'

@description('Optional Entra object ID (not email/client ID) of the personal Power BI reader.')
param powerBiReaderObjectId string = ''

var blobContributor = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
var blobReader = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  tags: {
    project: 'football-data-platform'
    environment: 'personal-portfolio'
  }
  properties: {
    accessTier: 'Hot'
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    allowCrossTenantReplication: false
    publicNetworkAccess: 'Enabled' // hosted runners and Power BI; Entra auth still mandatory
    networkAcls: {
      bypass: 'None'
      defaultAction: 'Allow'
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: 7
    }
    containerDeleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

resource state 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'fdp-state'
  properties: {
    publicAccess: 'None'
  }
}

resource bi 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'fdp-bi'
  properties: {
    publicAccess: 'None'
  }
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'fdp-github-identity'
  location: location
}

resource federation 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: identity
  name: 'github-main'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    audiences: [
      'api://AzureADTokenExchange'
    ]
    subject: 'repo:${githubRepository}:ref:refs/heads/main'
  }
}

resource stateWriter 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(state.id, identity.id, blobContributor)
  scope: state
  properties: {
    roleDefinitionId: blobContributor
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource biWriter 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(bi.id, identity.id, blobContributor)
  scope: bi
  properties: {
    roleDefinitionId: blobContributor
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource biReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(powerBiReaderObjectId)) {
  name: guid(bi.id, powerBiReaderObjectId, blobReader)
  scope: bi
  properties: {
    roleDefinitionId: blobReader
    principalId: powerBiReaderObjectId
    principalType: 'User'
  }
}

output storageAccount string = storage.name
output githubClientId string = identity.properties.clientId
output tenantId string = subscription().tenantId
output biContainer string = bi.name
