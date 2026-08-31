import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { EcsServiceConstruct } from '../constructs/ecs_service';
import { createTaskRole } from '../constructs/iam_role';
import { ServiceAlarms } from '../constructs/cloudwatch_alarms';
import { PLATFORM_API_PORT } from '../config/constants';

export interface PlatformApiStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  cluster: ecs.Cluster;
  platformSecrets: secretsmanager.ISecret;
  orchestratorServiceHost: string;
  redisUrl: string;
}

export class PlatformApiStack extends cdk.Stack {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: PlatformApiStackProps) {
    super(scope, id, props);

    const taskRole = createTaskRole(this, {
      serviceName: 'platform-api',
      secrets: [props.platformSecrets],
    });

    this.serviceConstruct = new EcsServiceConstruct(this, 'PlatformApi', {
      cluster: props.cluster,
      serviceName: 'platform-api',
      image: ecs.ContainerImage.fromAsset('../', { file: 'platform_api/Dockerfile' }),
      containerPort: PLATFORM_API_PORT,
      taskRole,
      cpu: 256,
      memoryLimitMiB: 512,
      enablePublicAlb: true,
      healthCheckPath: '/health',
      environment: {
        REDIS_URL: props.redisUrl,
        ORCHESTRATOR_URL: `http://${props.orchestratorServiceHost}:8001`,
        DEFAULT_QUOTA: '10000',
        USE_SECRETS_MANAGER: 'true',
        SECRETS_MANAGER_SECRET_ID: props.platformSecrets.secretName,
        AWS_REGION: this.region,
      },
    });

    // Platform API can call orchestrator
    this.serviceConstruct.securityGroup.addEgressRule(
      ec2.Peer.anyIpv4(),
      ec2.Port.tcp(8001),
      'Call orchestrator',
    );

    new ServiceAlarms(this, 'Alarms', {
      serviceName: 'platform-api',
      service: this.serviceConstruct.service,
    });

    new cdk.CfnOutput(this, 'PlatformApiUrl', {
      value: `http://${this.serviceConstruct.alb?.loadBalancerDnsName}`,
      description: 'Platform API public URL',
    });
  }
}
