import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { WebAcquisitionPlatformStack } from '../lib/stacks/web-acquisition-platform-stack';

interface TaskDefinitionResource {
  Properties: {
    Family: string;
    ContainerDefinitions: {
      Environment: {
        Name: string;
        Value?: string;
      }[];
      PortMappings?: {
        AppProtocol?: string;
        ContainerPort: number;
        Name: string;
      }[];
    }[];
  };
}

interface EcsServiceResource {
  DependsOn?: string | string[];
  Properties: {
    ServiceName: string;
  };
}

test('WebAcquisitionPlatformStack consolidates platform resources into one stack', () => {
  const serviceConnectNamespace = 'web-acquisition-dev.local';
  const app = new cdk.App();
  const vpcStack = new cdk.Stack(app, 'VpcStack', {
    env: {
      account: '123456789012',
      region: 'us-east-1',
    },
  });
  const vpc = new ec2.Vpc(vpcStack, 'Vpc', { maxAzs: 1 });
  const stack = new WebAcquisitionPlatformStack(app, 'web-acquisition-platform-test', {
    env: {
      account: '123456789012',
      region: 'us-east-1',
    },
    environmentName: 'dev',
    retainData: false,
    apiKeysSecretName: 'web-acquisition-platform-test-api-keys',
    allowedDomains: ['*'],
    domainRateLimits: {
      'nissan.oempartsonline.com': {
        requests_per_second: 0.5,
        burst: 2,
      },
    },
    serviceConnectNamespace,
    vpcId: 'vpc-00000000000000000',
    certificateArn: 'arn:aws:acm:us-east-1:123456789012:certificate/test-certificate',
    vpc,
    privateSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
  });

  const template = Template.fromStack(stack);
  template.resourceCountIs('AWS::ECS::Service', 4);
  template.resourceCountIs('AWS::S3::Bucket', 2);
  template.resourceCountIs('AWS::S3::BucketPolicy', 2);
  template.resourceCountIs('AWS::DynamoDB::Table', 3);
  template.resourceCountIs('AWS::SecretsManager::Secret', 4);
  template.hasResourceProperties('AWS::S3::Bucket', {
    BucketName: 'web-acquisition-platform-test-l1-cache',
  });
  template.hasResourceProperties('AWS::S3::Bucket', {
    BucketName: 'web-acquisition-platform-test-l2-cache',
  });
  template.hasResourceProperties('AWS::S3::BucketPolicy', {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({
          Action: 's3:*',
          Effect: 'Deny',
          Condition: {
            Bool: {
              'aws:SecureTransport': 'false',
            },
          },
        }),
      ]),
    },
  });
  template.hasResourceProperties('AWS::DynamoDB::Table', {
    TableName: 'web-acquisition-platform-test-domain-locks',
  });
  template.hasResourceProperties('AWS::DynamoDB::Table', {
    TableName: 'web-acquisition-platform-test-jobs',
  });
  template.hasResourceProperties('AWS::DynamoDB::Table', {
    TableName: 'web-acquisition-platform-test-token-usage',
  });
  template.hasResourceProperties('AWS::ElastiCache::ReplicationGroup', {
    ReplicationGroupId: 'web-acquisition-platform-test',
    Engine: 'valkey',
    EngineVersion: '7.2',
    CacheParameterGroupName: 'default.valkey7',
    TransitEncryptionEnabled: true,
  });
  template.hasResourceProperties('AWS::ElastiCache::SubnetGroup', {
    CacheSubnetGroupName: 'web-acquisition-platform-test',
  });
  for (const serviceName of ['egress-proxy-tcp', 'browser-service', 'orchestrator', 'platform-api']) {
    template.hasResourceProperties('AWS::Logs::LogGroup', {
      LogGroupName: `/web-acquisition-platform-test/${serviceName}`,
      RetentionInDays: 60,
    });
    template.hasResourceProperties('AWS::ECS::Service', {
      ServiceName: serviceName,
    });
    template.hasResourceProperties('AWS::ECS::TaskDefinition', {
      Family: `web-acquisition-platform-test-${serviceName}`,
    });
  }
  template.hasResourceProperties('AWS::ECS::Cluster', {
    ClusterName: 'web-acquisition-platform-test',
    ServiceConnectDefaults: {
      Namespace: Match.anyValue(),
    },
  });
  template.hasResourceProperties('AWS::ElasticLoadBalancingV2::LoadBalancer', {
    Name: 'web-acquisition-platform-test',
  });
  for (const alarmName of [
    'web-acquisition-platform-test-orchestrator-cpu-high',
    'web-acquisition-platform-test-orchestrator-memory-high',
    'web-acquisition-platform-test-platform-api-cpu-high',
    'web-acquisition-platform-test-platform-api-memory-high',
  ]) {
    template.hasResourceProperties('AWS::CloudWatch::Alarm', {
      AlarmName: alarmName,
    });
  }
  template.hasResourceProperties('AWS::ECS::Service', {
    ServiceName: 'orchestrator',
    ServiceConnectConfiguration: {
      Enabled: true,
      Namespace: serviceConnectNamespace,
      Services: Match.arrayWith([
        Match.objectLike({
          ClientAliases: [
            {
              DnsName: 'orchestrator',
              Port: 8001,
            },
          ],
          PortName: 'orchestrator-http',
          Timeout: {
            PerRequestTimeoutSeconds: 600,
            IdleTimeoutSeconds: 600,
          },
        }),
      ]),
    },
  });
  template.hasResourceProperties('AWS::ECS::Service', {
    ServiceName: 'browser-service',
    ServiceConnectConfiguration: {
      Enabled: true,
      Services: Match.arrayWith([
        Match.objectLike({
          PortName: 'browser-service-http',
          Timeout: {
            PerRequestTimeoutSeconds: 600,
            IdleTimeoutSeconds: 600,
          },
        }),
      ]),
    },
  });
  template.hasResourceProperties('AWS::ECS::TaskDefinition', {
    Family: 'web-acquisition-platform-test-orchestrator',
    ContainerDefinitions: Match.arrayWith([
      Match.objectLike({
        Environment: Match.arrayWith([
          {
            Name: 'ENVIRONMENT',
            Value: 'production',
          },
          {
            Name: 'ALLOWED_DOMAINS',
            Value: '["*"]',
          },
          {
            Name: 'METRICS_AUTH_REQUIRED',
            Value: 'true',
          },
          {
            Name: 'APP_ENVELOPE_ENCRYPTION_ENABLED',
            Value: 'false',
          },
        ]),
        Secrets: Match.arrayWith([
          Match.objectLike({
            Name: 'JWT_SECRET_KEY',
          }),
          Match.objectLike({
            Name: 'OPENAI_API_KEY',
          }),
        ]),
      }),
    ]),
  });
  const taskDefinitions = Object.values(template.findResources('AWS::ECS::TaskDefinition')) as TaskDefinitionResource[];
  const orchestratorTaskDefinition = taskDefinitions.find(
    (taskDefinition) => taskDefinition.Properties.Family === 'web-acquisition-platform-test-orchestrator',
  );
  expect(orchestratorTaskDefinition).toBeDefined();
  expect(orchestratorTaskDefinition?.Properties.ContainerDefinitions[0].Environment).not.toEqual(
    expect.arrayContaining([
      expect.objectContaining({ Name: 'KMS_BACKEND' }),
      expect.objectContaining({ Name: 'KMS_KEY_ID' }),
      expect.objectContaining({ Name: 'KMS_REGION' }),
      expect.objectContaining({ Name: 'ENCRYPTION_KEY' }),
    ]),
  );
  template.hasResourceProperties('AWS::ECS::TaskDefinition', {
    Family: 'web-acquisition-platform-test-platform-api',
    ContainerDefinitions: Match.arrayWith([
      Match.objectLike({
        Environment: Match.arrayWith([
          {
            Name: 'ENVIRONMENT',
            Value: 'production',
          },
        ]),
      }),
    ]),
  });
  for (const serviceName of ['egress-proxy-tcp', 'browser-service']) {
    template.hasResourceProperties('AWS::ECS::TaskDefinition', {
      Family: `web-acquisition-platform-test-${serviceName}`,
      ContainerDefinitions: Match.arrayWith([
        Match.objectLike({
          Environment: Match.arrayWith([
            {
              Name: 'ENVIRONMENT',
              Value: 'production',
            },
          ]),
        }),
      ]),
    });
  }
  template.hasResourceProperties('AWS::ECS::TaskDefinition', {
    Family: 'web-acquisition-platform-test-egress-proxy-tcp',
    ContainerDefinitions: Match.arrayWith([
      Match.objectLike({
        Environment: Match.arrayWith([
          {
            Name: 'DOMAIN_RATE_LIMITS',
            Value: '{"nissan.oempartsonline.com":{"requests_per_second":0.5,"burst":2}}',
          },
          {
            Name: 'ALLOWED_DOMAINS',
            Value: '["*"]',
          },
        ]),
      }),
    ]),
  });
  const egressProxyTaskDefinition = taskDefinitions.find(
    (taskDefinition) => taskDefinition.Properties.Family === 'web-acquisition-platform-test-egress-proxy-tcp',
  );
  const browserServiceTaskDefinition = taskDefinitions.find(
    (taskDefinition) => taskDefinition.Properties.Family === 'web-acquisition-platform-test-browser-service',
  );
  const platformApiTaskDefinition = taskDefinitions.find(
    (taskDefinition) => taskDefinition.Properties.Family === 'web-acquisition-platform-test-platform-api',
  );

  expect(egressProxyTaskDefinition?.Properties.ContainerDefinitions[0].PortMappings?.[0]).not.toHaveProperty('AppProtocol');
  for (const taskDefinition of [orchestratorTaskDefinition, browserServiceTaskDefinition, platformApiTaskDefinition]) {
    expect(taskDefinition?.Properties.ContainerDefinitions[0].PortMappings?.[0]).toMatchObject({
      AppProtocol: 'http',
    });
  }
  template.hasResourceProperties('AWS::EC2::SecurityGroupIngress', {
    Description: 'Platform API can call orchestrator',
    FromPort: 8001,
    IpProtocol: 'tcp',
    SourceSecurityGroupId: Match.anyValue(),
    ToPort: 8001,
  });
  template.hasResourceProperties('AWS::EC2::SecurityGroupIngress', {
    Description: 'Orchestrator can call browser service',
    FromPort: 8002,
    IpProtocol: 'tcp',
    SourceSecurityGroupId: Match.anyValue(),
    ToPort: 8002,
  });
  template.hasResourceProperties('AWS::EC2::SecurityGroupIngress', {
    Description: 'Egress proxy Redis access',
    FromPort: 6379,
    IpProtocol: 'tcp',
    SourceSecurityGroupId: Match.anyValue(),
    ToPort: 6379,
  });
  for (const groupDescription of [
    'Security group for platform-api',
    'Security group for orchestrator',
    'Security group for browser-service',
    'Security group for egress-proxy-tcp',
    'ElastiCache Redis accepts connections from approved service security groups',
  ]) {
    template.hasResourceProperties('AWS::EC2::SecurityGroup', {
      GroupDescription: groupDescription,
      SecurityGroupEgress: Match.arrayWith([
        {
          CidrIp: '0.0.0.0/0',
          Description: 'Allow all outbound traffic by default',
          IpProtocol: '-1',
        },
      ]),
    });
  }

  const serviceResources = template.findResources('AWS::ECS::Service') as Record<string, EcsServiceResource>;
  const serviceLogicalId = (serviceName: string): string => {
    const serviceEntry = Object.entries(serviceResources).find(([, resource]) => resource.Properties.ServiceName === serviceName);
    if (!serviceEntry) {
      throw new Error(`Service ${serviceName} not found`);
    }
    return serviceEntry[0];
  };
  const serviceDependencies = (serviceName: string): string[] => {
    const dependsOn = serviceResources[serviceLogicalId(serviceName)].DependsOn ?? [];
    return Array.isArray(dependsOn) ? dependsOn : [dependsOn];
  };

  const egressProxyService = serviceLogicalId('egress-proxy-tcp');
  const browserService = serviceLogicalId('browser-service');
  const orchestratorService = serviceLogicalId('orchestrator');

  expect(serviceDependencies('browser-service')).toEqual(expect.arrayContaining([egressProxyService]));
  expect(serviceDependencies('orchestrator')).toEqual(expect.arrayContaining([browserService, egressProxyService]));
  expect(serviceDependencies('platform-api')).toEqual(expect.arrayContaining([orchestratorService]));
});
