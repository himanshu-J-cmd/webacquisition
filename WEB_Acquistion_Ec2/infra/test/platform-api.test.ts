import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { PlatformApi } from '../lib/constructs/l3/platform-api';

function makeStack(app: cdk.App) {
  const stack = new cdk.Stack(app, 'PlatformApiStack');
  const vpc = new ec2.Vpc(stack, 'Vpc', { maxAzs: 1 });
  const cluster = new ecs.Cluster(stack, 'Cluster', { vpc });
  const secret = new secretsmanager.Secret(stack, 'Secret');
  const orchestratorSecurityGroup = new ec2.SecurityGroup(stack, 'OrchestratorSecurityGroup', { vpc });
  const redisSecurityGroup = new ec2.SecurityGroup(stack, 'RedisSecurityGroup', { vpc });

  new PlatformApi(stack, 'PlatformApi', {
    cluster,
    apiKeysSecret: secret,
    orchestratorSecurityGroup,
    orchestratorServiceHost: 'orchestrator.local',
    redisSecurityGroup,
    redisUrl: 'redis://redis:6379/0',
    serviceConnectNamespace: 'web-acquisition-dev.local',
    serviceName: 'platform-api',
  });

  return stack;
}

test('PlatformApi creates Fargate service', () => {
  const app = new cdk.App();
  const stack = makeStack(app);
  const template = Template.fromStack(stack);

  template.resourceCountIs('AWS::ECS::Service', 1);
  template.resourceCountIs('AWS::ElasticLoadBalancingV2::LoadBalancer', 0);
  template.hasResourceProperties('AWS::ECS::Service', {
    ServiceName: 'platform-api',
  });
  template.hasResourceProperties('AWS::ECS::TaskDefinition', {
    Family: 'platformapistack-platform-api',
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
  template.hasResourceProperties('AWS::CloudWatch::Alarm', {
    AlarmName: 'platformapistack-platform-api-cpu-high',
  });
  template.hasResourceProperties('AWS::CloudWatch::Alarm', {
    AlarmName: 'platformapistack-platform-api-memory-high',
  });
});
